"""FASE 4 (bloco B3): imagens reais pelo Nano Banana 2.1 (Gemini Interactions API), sem rede: formato da requisição
documentada, imagens de referência dos personagens chegando ao provedor, custo em reais pelo uso informado, erros
com reembolso, recusa por política de conteúdo, thumbnails com custo e reaproveitamento sem nova cobrança."""
import base64
import io
import json
import math
import uuid

import httpx
import pytest
from PIL import Image

from app.core.config import Settings, get_settings
from app.core.db import SessionLocal
from app.core.errors import ProviderError, ProviderNotConfigured
from app.models import GenerationJob, VideoAsset, VideoCharacter, VideoScene
from app.providers import gemini_image, registry
from app.providers.gemini_image import GeminiImage
from tests.conftest import make_user
from tests.test_youtube_production import P, _balance, _job, _new

API = "/api/v1"
KEY = "gemini-test-key-value-000"
USAGE = {"total_input_tokens": 400, "total_output_tokens": 1120, "total_thought_tokens": 100,
         "output_tokens_by_modality": [{"modality": "image", "tokens": 1120}]}


def _img(fmt="PNG", color=(200, 40, 40), size=(64, 36)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format=fmt)
    return buf.getvalue()


def _ok(data: bytes | None = None, mime="image/png", usage=USAGE) -> dict:
    body = {"id": "v1_x", "object": "interaction", "status": "completed", "model": "gemini-nano-banana-2.1",
            "steps": [{"type": "model_output", "content": [
                {"type": "image", "mime_type": mime, "data": base64.b64encode(data or _img()).decode()}]}]}
    if usage is not None:
        body["usage"] = usage
    return body


def _err(status: int, code: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": f"falha {code} {KEY}"}})


class FakeGemini:
    """Transporte simulado: guarda as requisições e devolve respostas na ordem (a última se repete)."""

    def __init__(self, *responses):
        self.requests, self.responses = [], list(responses) or [_ok()]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        r = self.responses[min(len(self.requests), len(self.responses)) - 1]
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, httpx.Response) else httpx.Response(200, json=r)

    def bodies(self) -> list[dict]:
        return [json.loads(r.content) for r in self.requests]


@pytest.fixture
def keys(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "GEMINI_API_KEY", KEY)
    monkeypatch.setattr(s, "USD_BRL_RATE", 5.5)
    monkeypatch.setattr(gemini_image.time, "sleep", lambda *_: None)


def _provider(fake) -> GeminiImage:
    return GeminiImage(transport=httpx.MockTransport(fake))


def _use(monkeypatch, fake) -> GeminiImage:
    p = _provider(fake)
    monkeypatch.setattr(registry, "get_image", lambda: p)
    return p


def _expected_cents(usage=USAGE) -> float:
    return (400 * 1.5 + 1120 * 30 + 100 * 7.5) / 1e6 * 5.5 * 100


# ---------------------------------------------------------------- provedor
def test_request_follows_documented_format_and_records_cost(keys, tmp_path):
    fake = FakeGemini()
    ref = tmp_path / "ref.jpg"
    ref.write_bytes(_img("JPEG"))
    out = tmp_path / "out.png"
    r = _provider(fake).generate_image(prompt="Um farol na tempestade", aspect="16:9", out_path=str(out), label="Cena 1",
                                       references=[("Nina", str(ref))])
    req = fake.requests[0]
    assert str(req.url) == "https://generativelanguage.googleapis.com/v1beta/interactions" and req.method == "POST"
    assert req.headers["x-goog-api-key"] == KEY and req.headers["Api-Revision"] == "2026-05-20"
    body = fake.bodies()[0]
    assert body["model"] == "gemini-nano-banana-2.1" and body["store"] is False
    assert body["response_format"] == {"type": "image", "mime_type": "image/png", "aspect_ratio": "16:9",
                                       "image_size": "1K", "delivery": "inline"}
    assert body["input"][0] == {"type": "text", "text": "Um farol na tempestade"}
    assert body["input"][1] == {"type": "text", "text": 'Reference image of the character "Nina":'}
    assert body["input"][2]["type"] == "image" and body["input"][2]["mime_type"] == "image/jpeg"
    assert base64.b64decode(body["input"][2]["data"]) == ref.read_bytes()  # a referência chega ao provedor
    with Image.open(out) as im:
        assert im.format == "PNG" and im.size == (64, 36)
    assert r.is_mock is False and r.provider == "gemini-image" and r.data["references"] == 1
    assert r.cost_cents == pytest.approx(_expected_cents())
    assert "usage" not in r.data  # add_cost leria "usage" como tokens de LLM e contaria em dobro


def test_at_most_four_character_references_and_missing_files_are_skipped(keys, tmp_path):
    fake = FakeGemini()
    refs = []
    for i in range(6):
        p = tmp_path / f"r{i}.png"
        p.write_bytes(_img(color=(i * 30, 0, 0)))
        refs.append((f"P{i}", str(p)))
    _provider(fake).generate_image(prompt="x", aspect="9:16", out_path=str(tmp_path / "o.png"), label="c",
                                   references=[("Sumiu", str(tmp_path / "nao-existe.png"))] + refs)
    images = [p for p in fake.bodies()[0]["input"] if p["type"] == "image"]
    assert len(images) == 4 and base64.b64decode(images[0]["data"]) == (tmp_path / "r0.png").read_bytes()


def test_without_usage_the_documented_token_price_is_recorded(keys, tmp_path):
    r = _provider(FakeGemini(_ok(usage=None))).generate_image(prompt="x", aspect="1:1", out_path=str(tmp_path / "o.png"), label="c")
    assert r.cost_cents == pytest.approx(0.0336 * 5.5 * 100)


def test_jpeg_answer_is_stored_as_png(keys, tmp_path):
    out = tmp_path / "o.png"
    _provider(FakeGemini(_ok(_img("JPEG"), "image/jpeg"))).generate_image(prompt="x", aspect="16:9", out_path=str(out), label="c")
    with Image.open(out) as im:
        assert im.format == "PNG"


@pytest.mark.parametrize("response,code", [
    (_err(401, "authentication"), "provider_auth"), (_err(403, "permission_denied"), "provider_auth"),
    (_err(402, "payment_required"), "provider_billing"), (_err(400, "image_safety"), "content_policy"),
    (_err(400, "prohibited_content"), "content_policy"), (_err(400, "invalid_request"), "provider_error"),
    (_err(429, "quota_exceeded"), "provider_error"), (_err(504, "deadline_exceeded"), "provider_error"),
])
def test_errors_are_technical_without_retry_and_hide_the_key(keys, tmp_path, response, code):
    fake = FakeGemini(response)
    out = tmp_path / "o.png"
    with pytest.raises(ProviderError) as e:
        _provider(fake).generate_image(prompt="x", aspect="16:9", out_path=str(out), label="c")
    assert e.value.code == code and len(fake.requests) == 1 and not out.exists()
    assert KEY not in e.value.message


def test_rate_limit_and_unavailable_are_retried(keys, tmp_path):
    fake = FakeGemini(_err(429, "rate_limit_exceeded"), _err(503, "service_unavailable"), _ok())
    _provider(fake).generate_image(prompt="x", aspect="16:9", out_path=str(tmp_path / "o.png"), label="c")
    assert len(fake.requests) == 3
    fake = FakeGemini(_err(503, "service_unavailable"))
    with pytest.raises(ProviderError):
        _provider(fake).generate_image(prompt="x", aspect="16:9", out_path=str(tmp_path / "p.png"), label="c")
    assert len(fake.requests) == 3


def test_connection_failure_is_retried_but_timeout_after_sending_is_not(keys, tmp_path):
    fake = FakeGemini(httpx.ConnectError("sem rede"), _ok())
    _provider(fake).generate_image(prompt="x", aspect="16:9", out_path=str(tmp_path / "o.png"), label="c")
    assert len(fake.requests) == 2
    fake = FakeGemini(httpx.ReadTimeout("lento"), _ok())
    with pytest.raises(ProviderError):
        _provider(fake).generate_image(prompt="x", aspect="16:9", out_path=str(tmp_path / "p.png"), label="c")
    assert len(fake.requests) == 1  # a imagem pode ter sido gerada e cobrada: não repete


@pytest.mark.parametrize("body,code", [
    ({"status": "failed", "steps": [], "usage": USAGE}, "no_image"),
    ({"status": "failed", "steps": [], "error": {"code": "image_safety", "message": "bloqueado"}}, "content_policy"),
    ({"status": "completed", "steps": [{"type": "model_output", "content": [{"type": "text", "text": "Não posso."}]}]}, "no_image"),
    ({"status": "completed", "steps": [{"type": "model_output", "content": [
        {"type": "image", "mime_type": "image/png", "data": base64.b64encode(b"nao-e-imagem").decode()}]}]}, "provider_error"),
    ({"status": "completed", "steps": [{"type": "model_output", "content": [
        {"type": "image", "mime_type": "image/png", "data": "@@@"}]}]}, "no_image"),
])
def test_answers_without_a_valid_image_fail_cleanly(keys, tmp_path, body, code):
    out = tmp_path / "o.png"
    with pytest.raises(ProviderError) as e:
        _provider(FakeGemini(body)).generate_image(prompt="x", aspect="16:9", out_path=str(out), label="c")
    assert e.value.code == code and not out.exists()


def test_not_configured_and_invalid_options(monkeypatch, keys, tmp_path):
    fake = FakeGemini()
    with pytest.raises(ProviderError) as e:
        _provider(fake).generate_image(prompt="x", aspect="7:3", out_path=str(tmp_path / "o.png"), label="c")
    assert e.value.code == "image_aspect"
    bad = tmp_path / "ref.gif"
    bad.write_bytes(b"GIF89a")
    with pytest.raises(ProviderError) as e:
        _provider(fake).generate_image(prompt="x", aspect="16:9", out_path=str(tmp_path / "o.png"), label="c", references=[("X", str(bad))])
    assert e.value.code == "image_reference" and not fake.requests
    monkeypatch.setattr(get_settings(), "GEMINI_API_KEY", None)
    assert not GeminiImage().configured()
    with pytest.raises(ProviderNotConfigured):
        GeminiImage().generate_image(prompt="x", aspect="16:9", out_path=str(tmp_path / "o.png"), label="c")


def test_registry_selects_gemini(monkeypatch):
    monkeypatch.setattr(get_settings(), "IMAGE_PROVIDER", "gemini")
    registry.get_image.cache_clear()
    try:
        assert isinstance(registry.get_image(), GeminiImage) and registry.status()["image"]["mode"] == "live"
    finally:
        registry.get_image.cache_clear()


def test_production_requires_gemini_key_and_exchange_rate():
    base = dict(_env_file=None, ENV="production", IMAGE_PROVIDER="gemini")
    errors = " ".join(Settings(**base).production_errors())
    assert "GEMINI_API_KEY" in errors and "USD_BRL_RATE" in errors
    ok = " ".join(Settings(**base, GEMINI_API_KEY="k", USD_BRL_RATE=5.5).production_errors())
    assert "GEMINI" not in ok and "USD_BRL_RATE" not in ok
    s = Settings(_env_file=None)
    assert s.GEMINI_IMAGE_MODEL == "gemini-nano-banana-2.1" and s.GEMINI_IMAGE_SIZE == "1K"


# ---------------------------------------------------------------- referência do personagem
def _character(client, h, name="Nina", ref: bytes | None = None) -> dict:
    c = client.post(f"{API}/characters", json={"name": name, "visual_traits": "cabelo roxo"}, headers=h).json()
    if ref is not None:
        r = client.post(f"{API}/characters/{c['id']}/reference", files={"file": ("nina.png", ref, "image/png")}, headers=h)
        assert r.status_code == 200, r.text
        c = r.json()
    return c


def test_character_reference_upload_replace_remove_and_isolation(client):
    _, h = make_user()
    c = _character(client, h, ref=_img(size=(3000, 2000)))
    assert c["reference_url"]
    with SessionLocal() as db:
        first = db.get(VideoCharacter, uuid.UUID(c["id"])).reference_asset_id
        a = db.get(VideoAsset, first)
        assert a.kind == "character_ref" and a.content_type == "image/jpeg" and max(a.width, a.height) == 1536
    assert client.get(f"{API}/characters", headers=h).json()[0]["reference_url"]
    r = client.post(f"{API}/characters/{c['id']}/reference", files={"file": ("n.png", _img(color=(0, 90, 0)), "image/png")}, headers=h)
    with SessionLocal() as db:
        assert db.get(VideoAsset, first) is None  # a anterior é apagada ao trocar
    bad = client.post(f"{API}/characters/{c['id']}/reference", files={"file": ("n.txt", b"texto", "text/plain")}, headers=h)
    assert bad.status_code == 422 and bad.json()["code"] == "bad_image"
    _, other = make_user()
    assert client.post(f"{API}/characters/{c['id']}/reference", files={"file": ("n.png", _img(), "image/png")},
                       headers=other).status_code == 404
    assert client.delete(f"{API}/characters/{c['id']}/reference", headers=h).json()["reference_url"] is None
    r = client.post(f"{API}/characters/{c['id']}/reference", files={"file": ("n.png", _img(), "image/png")}, headers=h)
    with SessionLocal() as db:
        ref_id = db.get(VideoCharacter, uuid.UUID(c["id"])).reference_asset_id
    assert client.delete(f"{API}/characters/{c['id']}", headers=h).status_code == 204
    with SessionLocal() as db:
        assert db.get(VideoAsset, ref_id) is None


# ---------------------------------------------------------------- Estúdio YouTube
def _scripted(client, h, **kw):
    pid = _new(client, h, **kw)["id"]
    _job(client, f"{P}/{pid}/script", h, f"s-{pid}")
    client.post(f"{P}/{pid}/approve", json={"step": "script"}, headers=h)
    return pid


def _ref_bytes(cid) -> bytes:
    from app.providers.registry import get_storage

    with SessionLocal() as db:
        a = db.get(VideoAsset, db.get(VideoCharacter, uuid.UUID(cid)).reference_asset_id)
        key = a.storage_key
    import tempfile, os
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "r.jpg")
        get_storage().get_file(key, p)
        return open(p, "rb").read()


def test_youtube_scenes_send_character_reference_record_cost_and_are_not_regenerated(client, monkeypatch, keys):
    fake = FakeGemini()
    _use(monkeypatch, fake)
    u, h = make_user(balance=2000)
    c = _character(client, h, ref=_img())
    pid = _scripted(client, h, character_ids=[c["id"]])
    with SessionLocal() as db:
        scenes = db.query(VideoScene).filter(VideoScene.project_id == uuid.UUID(pid)).order_by(VideoScene.index).all()
        scenes[0].character_ids = [c["id"]]
        db.commit()
        n = len(scenes)
    job = _job(client, f"{P}/{pid}/produce", h, "p1")
    assert job["status"] == "succeeded", job
    bodies = fake.bodies()
    assert len(bodies) == n
    first_refs = [p for p in bodies[0]["input"] if p["type"] == "image"]
    assert len(first_refs) == 1 and base64.b64decode(first_refs[0]["data"]) == _ref_bytes(c["id"])
    assert all(len(b["input"]) == 1 for b in bodies[1:])  # cenas sem o personagem não enviam referência
    assert all(b["response_format"]["aspect_ratio"] == "16:9" for b in bodies)
    with SessionLocal() as db:
        j = db.get(GenerationJob, uuid.UUID(job["id"]))
        assert j.provider_cost_cents >= math.ceil(n * _expected_cents())
        logs = [e for e in j.logs if e["stage"] == "images" and e.get("data")]
        assert logs and logs[0]["data"] == {"provider": "gemini-image", "mode": "live", "references": 1}
        imgs = db.query(VideoAsset).filter(VideoAsset.project_id == uuid.UUID(pid), VideoAsset.kind == "image").all()
        assert len(imgs) == n and not any(a.is_mock for a in imgs)
    before = _balance(u.id)
    assert _job(client, f"{P}/{pid}/produce", h, "p2")["status"] == "succeeded"
    assert len(fake.requests) == n and before - _balance(u.id) == int(get_settings().PRICE_YT_RENDER_PER_MINUTE)


def test_thumbnails_record_provider_cost(client, monkeypatch, keys):
    fake = FakeGemini()
    _use(monkeypatch, fake)
    _, h = make_user(balance=500)
    pid = _scripted(client, h)
    job = _job(client, f"{P}/{pid}/thumbnails/generate", h, "th", {"count": 2})
    assert job["status"] == "succeeded", job
    assert len(fake.requests) == 2 and all(b["response_format"]["aspect_ratio"] == "16:9" for b in fake.bodies())
    with SessionLocal() as db:
        assert db.get(GenerationJob, uuid.UUID(job["id"])).provider_cost_cents >= math.ceil(2 * _expected_cents())


@pytest.mark.parametrize("response,code", [(_err(400, "image_safety"), "content_policy"), (_err(401, "authentication"), "provider_auth")])
def test_image_failure_after_reservation_refunds_discards_and_hides_key(client, monkeypatch, keys, response, code):
    fake = FakeGemini(_ok(), response)
    _use(monkeypatch, fake)
    u, h = make_user(balance=2000)
    pid = _scripted(client, h)
    before = _balance(u.id)
    job = _job(client, f"{P}/{pid}/produce", h, "pf")
    assert job["status"] == "failed" and _balance(u.id) == before  # reembolso integral
    with SessionLocal() as db:
        j = db.get(GenerationJob, uuid.UUID(job["id"]))
        assert j.failure_kind == "technical" and j.error_code == code
        assert KEY not in json.dumps({"logs": j.logs, "error": j.error_message, "job": job}, default=str)
        assert not db.query(VideoAsset).filter(VideoAsset.project_id == uuid.UUID(pid), VideoAsset.kind == "image").count()


# ---------------------------------------------------------------- Vídeo 3D
def test_story_images_send_character_reference_and_record_cost(client, monkeypatch, keys):
    fake = FakeGemini()
    _use(monkeypatch, fake)
    _, h = make_user(balance=500)
    c = _character(client, h, ref=_img())
    p = client.post(f"{API}/projects", json={"type": "stories", "title": "História"}, headers=h).json()
    job = client.post(f"{API}/stories/projects/{p['id']}/script",
                      json={"prompt": "Nina descobre uma cidade flutuante", "duration_seconds": 30, "character_ids": [c["id"]]},
                      headers=h).json()
    assert job["status"] == "succeeded", job
    g = client.post(f"{API}/stories/projects/{p['id']}/generate", headers=h).json()
    assert g["status"] == "succeeded", g
    bodies = fake.bodies()
    ref = _ref_bytes(c["id"])
    assert bodies and all(b["input"][1]["text"] == 'Reference image of the character "Nina":' for b in bodies)
    assert all(base64.b64decode(b["input"][2]["data"]) == ref for b in bodies)
    assert all(b["response_format"]["aspect_ratio"] == "9:16" for b in bodies)
    with SessionLocal() as db:
        assert db.get(GenerationJob, uuid.UUID(g["id"])).provider_cost_cents >= math.ceil(len(bodies) * _expected_cents())


def test_scene_with_two_characters_labels_each_reference_in_scene_order(client, monkeypatch, keys):
    fake = FakeGemini()
    _use(monkeypatch, fake)
    _, h = make_user(balance=2000)
    nina = _character(client, h, "Nina", ref=_img(color=(200, 0, 0)))
    leo = _character(client, h, "Leo", ref=_img(color=(0, 0, 200)))
    sem = _character(client, h, "Sem Foto")
    pid = _scripted(client, h, character_ids=[nina["id"], leo["id"], sem["id"]])
    with SessionLocal() as db:
        sc = db.query(VideoScene).filter(VideoScene.project_id == uuid.UUID(pid)).order_by(VideoScene.index).first()
        sc.character_ids = [leo["id"], sem["id"], nina["id"]]
        db.commit()
    assert _job(client, f"{P}/{pid}/produce", h, "two")["status"] == "succeeded"
    parts = fake.bodies()[0]["input"][1:]
    assert len(parts) == 4  # personagem sem foto não entra
    assert [p.get("text") for p in parts[0::2]] == ['Reference image of the character "Leo":',
                                                   'Reference image of the character "Nina":']
    assert base64.b64decode(parts[1]["data"]) == _ref_bytes(leo["id"])
    assert base64.b64decode(parts[3]["data"]) == _ref_bytes(nina["id"])


def test_failed_save_keeps_previous_reference_file_and_discards_the_new_one(client, monkeypatch):
    from sqlalchemy.orm import Session

    _, h = make_user()
    c = _character(client, h, ref=_img())
    with SessionLocal() as db:
        old = db.get(VideoAsset, db.get(VideoCharacter, uuid.UUID(c["id"])).reference_asset_id).storage_key
    before = _ref_bytes(c["id"])
    storage = registry.get_storage()
    deleted, real_delete = [], storage.delete
    monkeypatch.setattr(storage, "delete", lambda key: (deleted.append(key), real_delete(key)))
    monkeypatch.setattr(Session, "commit", lambda self: (_ for _ in ()).throw(RuntimeError("banco indisponível")))
    r = client.post(f"{API}/characters/{c['id']}/reference", files={"file": ("n.png", _img(color=(0, 90, 0)), "image/png")}, headers=h)
    assert r.status_code == 500
    monkeypatch.undo()
    assert old not in deleted and len(deleted) == 1  # só o arquivo recém-enviado foi descartado
    assert _ref_bytes(c["id"]) == before  # a referência anterior continua íntegra no banco e no armazenamento


def test_storage_failure_after_saving_does_not_break_the_change(client, monkeypatch):
    _, h = make_user()
    c = _character(client, h, ref=_img())

    def boom(key):
        raise OSError("armazenamento indisponível")

    monkeypatch.setattr(registry.get_storage(), "delete", boom)
    r = client.delete(f"{API}/characters/{c['id']}/reference", headers=h)
    assert r.status_code == 200 and r.json()["reference_url"] is None
