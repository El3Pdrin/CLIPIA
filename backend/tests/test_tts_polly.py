"""FASE 4 (bloco B2): narração real pelo Amazon Polly (Neural), sem rede: requisição validada pelo modelo oficial do
botocore (Stubber), vozes e textos livres antigos, divisão de textos longos, custo em reais, erros com reembolso,
reaproveitamento sem nova cobrança, prévia guardada e idioma sem voz bloqueado antes de cobrar."""
import io
import json
import math
import uuid

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from botocore.response import StreamingBody
from botocore.stub import Stubber

from app.core.config import Settings, get_settings
from app.core.db import SessionLocal
from app.core.errors import ProviderError, ProviderNotConfigured
from app.models import GenerationJob, VideoAsset
from app.providers import polly, registry
from app.providers.polly import PollyTTS, resolve_voice, split_text
from tests.conftest import make_user
from tests.test_pipelines import _story
from tests.test_youtube_production import P, _balance, _job, _new

API = "/api/v1"
KEY_ID, SECRET = "AKIATESTPOLLYKEY0000", "polly-test-secret-value"


def _audio(data: bytes = b"\xff\xfbMP3") -> StreamingBody:
    return StreamingBody(io.BytesIO(data), len(data))


@pytest.fixture
def keys(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "POLLY_ACCESS_KEY_ID", KEY_ID)
    monkeypatch.setattr(s, "POLLY_SECRET_ACCESS_KEY", SECRET)
    monkeypatch.setattr(s, "USD_BRL_RATE", 5.5)


def _stubbed():
    client = boto3.client("polly", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="y")
    return client, Stubber(client)


class FakePolly:
    """Cliente simulado para os fluxos completos: conta as chamadas e pode falhar numa chamada específica."""

    def __init__(self, fail_on: int | None = None, code: str = "UnrecognizedClientException"):
        self.calls, self.fail_on, self.code = [], fail_on, code

    def synthesize_speech(self, **kw):
        self.calls.append(kw)
        if self.fail_on and len(self.calls) == self.fail_on:
            raise ClientError({"Error": {"Code": self.code, "Message": f"invalid token {KEY_ID}"}}, "SynthesizeSpeech")
        return {"AudioStream": _audio(), "ContentType": "audio/mpeg", "RequestCharacters": len(kw["Text"])}


def _use(monkeypatch, client) -> PollyTTS:
    p = PollyTTS(client=client)
    monkeypatch.setattr(registry, "get_tts", lambda: p)
    return p


# ---------------------------------------------------------------- vozes
@pytest.mark.parametrize("voice,lang,expected", [
    ("Camila", "pt-BR", "Camila"), ("Vitória", "pt-BR", "Vitoria"), ("thiago", "pt-BR", "Thiago"),
    ("feminina, calma", "pt-BR", "Camila"), ("masculina, entusiasmada", "pt-BR", "Thiago"), ("", "pt-BR", "Camila"),
    (None, None, "Camila"), ("voz romântica", "pt-BR", "Camila"), ("female", "en-US", "Joanna"), ("male", "en", "Matthew"),
    ("masculina", "pt-PT", "Ines"), ("Andrés", "es-MX", "Andres"), ("qualquer", "fr-FR", None),
])
def test_saved_voice_text_maps_to_a_neural_voice(voice, lang, expected):
    assert resolve_voice(voice, lang) == expected


def test_voice_ids_exist_in_the_official_polly_model():
    enum = set(boto3.client("polly", region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="y")
               .meta.service_model.shape_for("VoiceId").enum)
    assert {v for voices in polly.VOICES.values() for v, _, _ in voices} <= enum


def test_long_text_is_split_below_the_billing_limit():
    text = " ".join(f"Frase número {i} da narração." for i in range(400)) + " " + "palavra " * 500
    parts = split_text(text)
    assert len(parts) > 2 and all(len(p) <= polly.MAX_CHARS for p in parts)
    assert " ".join(parts).split() == text.split()  # nada se perde nem se repete


# ---------------------------------------------------------------- requisição e custo
def test_request_follows_official_model_and_records_cost(keys, tmp_path):
    client, stub = _stubbed()
    stub.add_response("synthesize_speech", {"AudioStream": _audio(b"AUDIO"), "ContentType": "audio/mpeg", "RequestCharacters": 840},
                      {"Engine": "neural", "OutputFormat": "mp3", "SampleRate": "24000", "Text": "Olá, mundo.", "TextType": "text",
                       "VoiceId": "Thiago"})
    out = tmp_path / "v.mp3"
    with stub:
        r = PollyTTS(client=client).synthesize(text="Olá, mundo.", voice="masculina", language="pt-BR", out_path=str(out),
                                               duration_hint=4)
    stub.assert_no_pending_responses()
    assert out.read_bytes() == b"AUDIO" and not r.is_mock and r.provider == "polly"
    assert r.data == {"voice": "Thiago", "characters": 840}
    assert r.cost_cents == pytest.approx(840 / 1_000_000 * 16 * 5.5 * 100)  # 1 min de fala ≈ R$ 0,074


def test_long_narration_uses_several_requests_in_one_file(keys, tmp_path):
    client, stub = _stubbed()
    text = "Primeira frase longa. " * 200  # 4.400 caracteres
    for i, part in enumerate(split_text(text)):
        stub.add_response("synthesize_speech", {"AudioStream": _audio(f"P{i}".encode()), "RequestCharacters": len(part)},
                          {"Engine": "neural", "OutputFormat": "mp3", "SampleRate": "24000", "Text": part, "TextType": "text",
                           "VoiceId": "Camila"})
    out = tmp_path / "v.mp3"
    with stub:
        r = PollyTTS(client=client).synthesize(text=text, voice=None, language="pt-BR", out_path=str(out), duration_hint=60)
    assert out.read_bytes() == b"P0P1" and r.data["characters"] == len(text.strip()) - 1  # espaço da divisão não é enviado


def test_empty_narration_is_silent_and_free(keys, tmp_path):
    fake = FakePolly()
    r = PollyTTS(client=fake).synthesize(text="  ", voice=None, language="pt-BR", out_path=str(tmp_path / "v.mp3"), duration_hint=1)
    assert r.data["silent"] is True and r.cost_cents == 0 and not fake.calls


def test_missing_keys_mean_not_configured(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "POLLY_ACCESS_KEY_ID", None)
    fake = FakePolly()
    p = PollyTTS(client=fake)
    assert p.configured() is False
    with pytest.raises(ProviderNotConfigured):
        p.synthesize(text="Oi", voice=None, language="pt-BR", out_path=str(tmp_path / "v.mp3"), duration_hint=1)
    assert not fake.calls


# ---------------------------------------------------------------- erros
@pytest.mark.parametrize("code,expected", [("UnrecognizedClientException", "provider_auth"), ("AccessDeniedException", "provider_auth"),
                                           ("TextLengthExceededException", "provider_error"), ("ThrottlingException", "provider_error"),
                                           ("ServiceFailureException", "provider_error")])
def test_provider_errors_are_technical_and_leave_no_partial_audio(keys, tmp_path, code, expected):
    client, stub = _stubbed()
    stub.add_response("synthesize_speech", {"AudioStream": _audio(b"P0"), "RequestCharacters": 10})
    stub.add_client_error("synthesize_speech", service_error_code=code, http_status_code=400)
    out = tmp_path / "v.mp3"
    with stub, pytest.raises(ProviderError) as e:
        PollyTTS(client=client).synthesize(text="Frase longa. " * 300, voice=None, language="pt-BR", out_path=str(out),
                                           duration_hint=60)
    assert e.value.code == expected and not out.exists()  # áudio pela metade nunca é usado


def test_connection_failure_is_technical(keys, tmp_path):
    class Down:
        def synthesize_speech(self, **kw):
            raise EndpointConnectionError(endpoint_url="https://polly.us-east-1.amazonaws.com")

    with pytest.raises(ProviderError, match="comunicação"):
        PollyTTS(client=Down()).synthesize(text="Oi", voice=None, language="pt-BR", out_path=str(tmp_path / "v.mp3"), duration_hint=1)


def test_language_without_voice_fails_in_the_provider(keys, tmp_path):
    with pytest.raises(ProviderError) as e:
        PollyTTS(client=FakePolly()).synthesize(text="Bonjour", voice=None, language="fr-FR", out_path=str(tmp_path / "v.mp3"),
                                                duration_hint=1)
    assert e.value.code == "tts_language"


# ---------------------------------------------------------------- configuração
def test_registry_selects_polly(monkeypatch):
    monkeypatch.setattr(get_settings(), "TTS_PROVIDER", "polly")
    registry.get_tts.cache_clear()
    try:
        assert isinstance(registry.get_tts(), PollyTTS) and registry.status()["tts"]["mode"] == "live"
    finally:
        registry.get_tts.cache_clear()


def test_production_requires_polly_keys_and_exchange_rate():
    base = dict(_env_file=None, ENV="production", TTS_PROVIDER="polly")
    errors = " ".join(Settings(**base).production_errors())
    assert "POLLY_ACCESS_KEY_ID" in errors and "USD_BRL_RATE" in errors
    ok = " ".join(Settings(**base, POLLY_ACCESS_KEY_ID="k", POLLY_SECRET_ACCESS_KEY="s", USD_BRL_RATE=5.5).production_errors())
    assert "POLLY" not in ok and "USD_BRL_RATE" not in ok
    assert Settings(_env_file=None).POLLY_REGION == "us-east-1"  # Neural não existe em sa-east-1


def test_voice_catalog_endpoint(client, monkeypatch, keys):
    _use(monkeypatch, FakePolly())
    _, h = make_user()
    r = client.get(f"{P}/voices", params={"language": "pt-BR"}, headers=h).json()
    assert r["provider"] == "polly" and r["supported"] is True
    assert r["voices"] == [{"id": "Camila", "name": "Camila", "gender": "F"}, {"id": "Vitoria", "name": "Vitória", "gender": "F"},
                           {"id": "Thiago", "name": "Thiago", "gender": "M"}]
    r = client.get(f"{P}/voices", params={"language": "fr-FR"}, headers=h).json()
    assert r["supported"] is False and r["voices"] == []
    assert client.get(f"{P}/voices", headers={}).status_code == 401


# ---------------------------------------------------------------- Estúdio YouTube
def _scripted(client, h, **kw):
    pid = _new(client, h, **kw)["id"]
    _job(client, f"{P}/{pid}/script", h, f"s-{pid}")
    client.post(f"{P}/{pid}/approve", json={"step": "script"}, headers=h)
    return pid


def test_youtube_production_uses_polly_records_cost_and_never_resynthesizes(client, monkeypatch, keys):
    fake = FakePolly()
    _use(monkeypatch, fake)
    u, h = make_user(balance=1000)
    pid = _scripted(client, h)
    job = _job(client, f"{P}/{pid}/produce", h, "p1")
    assert job["status"] == "succeeded", job
    d = client.get(f"{P}/{pid}", headers=h).json()
    narrated = [s for s in d["scenes"] if (s.get("narration") or "").strip()]
    assert len(fake.calls) == len(narrated) and {c["VoiceId"] for c in fake.calls} == {"Camila"}
    chars = sum(len(c["Text"]) for c in fake.calls)
    with SessionLocal() as db:
        j = db.get(GenerationJob, uuid.UUID(job["id"]))
        assert j.provider_cost_cents >= math.ceil(chars / 1_000_000 * 16 * 5.5 * 100)
        voice_logs = [entry for entry in j.logs if entry["stage"] == "voice" and entry.get("data")]
        assert voice_logs and all(entry["data"] == {"provider": "polly", "mode": "live"} for entry in voice_logs)
        audios = db.query(VideoAsset).filter(VideoAsset.project_id == uuid.UUID(pid), VideoAsset.kind == "audio").all()
        assert len(audios) == len(narrated) and not any(a.is_mock for a in audios)
    # nada mudou: novo render não sintetiza nem cobra narração de novo
    q = client.get(f"{P}/{pid}/quote", params={"step": "produce"}, headers=h).json()["credits"]
    assert q == int(get_settings().PRICE_YT_RENDER_PER_MINUTE)  # só a montagem: narração não entra de novo
    before = _balance(u.id)
    assert _job(client, f"{P}/{pid}/produce", h, "p2")["status"] == "succeeded"
    assert len(fake.calls) == len(narrated) and before - _balance(u.id) == q


def test_voice_preview_is_stored_and_reused(client, monkeypatch, keys):
    fake = FakePolly()
    _use(monkeypatch, fake)
    u, h = make_user(balance=200)
    pid = _new(client, h)["id"]
    before = _balance(u.id)
    a = client.post(f"{P}/{pid}/voice-preview", headers=h).json()
    b = client.post(f"{P}/{pid}/voice-preview", headers=h).json()
    assert a["available"] and b["available"] and len(fake.calls) == 1  # mesma voz e idioma: sem nova síntese
    client.patch(f"{P}/{pid}/audio", json={"voice": "Thiago"}, headers=h)
    assert client.post(f"{P}/{pid}/voice-preview", headers=h).json()["available"] and len(fake.calls) == 2
    assert fake.calls[1]["VoiceId"] == "Thiago" and _balance(u.id) == before  # prévia é gratuita


def test_language_without_voice_blocks_before_charging(client, monkeypatch, keys):
    fake = FakePolly()
    _use(monkeypatch, fake)
    u, h = make_user(balance=1000)
    pid = _scripted(client, h, language="fr-FR")
    before = _balance(u.id)
    r = client.post(f"{P}/{pid}/produce", headers={**h, "Idempotency-Key": "fr"})
    assert r.status_code == 422 and r.json()["code"] == "tts_language"
    assert _balance(u.id) == before and not fake.calls
    r = client.post(f"{P}/{pid}/voice-preview", headers=h)
    assert r.status_code == 422 and not fake.calls


def test_voice_failure_after_reservation_refunds_and_hides_keys(client, monkeypatch, keys):
    fake = FakePolly(fail_on=2)
    _use(monkeypatch, fake)
    u, h = make_user(balance=1000)
    pid = _scripted(client, h)
    before = _balance(u.id)
    job = _job(client, f"{P}/{pid}/produce", h, "pf")
    assert job["status"] == "failed" and _balance(u.id) == before  # reembolso integral
    with SessionLocal() as db:
        j = db.get(GenerationJob, uuid.UUID(job["id"]))
        dumped = json.dumps({"logs": j.logs, "error": j.error_message, "job": job}, default=str)
        assert j.failure_kind == "technical" and j.error_code == "provider_auth"
        assert KEY_ID not in dumped and SECRET not in dumped


# ---------------------------------------------------------------- Vídeo 3D
def test_story_narration_uses_polly_records_cost_and_is_reused(client, monkeypatch, keys):
    fake = FakePolly()
    _use(monkeypatch, fake)
    _, h = make_user(balance=500)
    pid, script = _story(client, h, 30)
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers=h).json()
    assert g["status"] == "succeeded", g
    narrated = [s for s in script["scenes"] if (s.get("narration") or "").strip()]
    assert len(fake.calls) == len(narrated)
    with SessionLocal() as db:
        assert db.get(GenerationJob, uuid.UUID(g["id"])).provider_cost_cents >= 1
    scenes = [s for s in client.get(f"{API}/projects/{pid}", headers=h).json()["scenes"] if s["kind"] != "clip"]
    e = client.post(f"{API}/stories/projects/{pid}/edits",
                    json={"edit_type": "caption", "scene_id": scenes[0]["id"], "payload": {"caption": "Nova"}}, headers=h).json()
    assert e["status"] == "succeeded" and len(fake.calls) == len(narrated)  # narração já paga é reaproveitada


def test_story_in_language_without_voice_is_blocked_before_charging(client, monkeypatch, keys):
    fake = FakePolly()
    _use(monkeypatch, fake)
    u, h = make_user(balance=500)
    p = client.post(f"{API}/projects", json={"type": "stories", "title": "Histoire"}, headers=h).json()
    job = client.post(f"{API}/stories/projects/{p['id']}/script",
                      json={"prompt": "Une aventure", "duration_seconds": 30, "language": "fr-FR"}, headers=h).json()
    assert job["status"] == "succeeded", job
    before = _balance(u.id)
    r = client.post(f"{API}/stories/projects/{p['id']}/generate", headers=h)
    assert r.status_code == 422 and r.json()["code"] == "tts_language" and _balance(u.id) == before and not fake.calls
