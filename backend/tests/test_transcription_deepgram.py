"""FASE 4 (bloco B1): transcrição real pelo Deepgram, sem rede (httpx.MockTransport): requisição documentada,
tempo por palavra, erros sem cobrança em dobro, custo em reais, legenda karaokê e o fluxo completo do AI Clips."""
import json
import uuid
from pathlib import Path

import httpx
import pytest

from app.core.config import Settings, get_settings
from app.core.db import SessionLocal
from app.core.errors import ProviderError, ProviderNotConfigured
from app.media import ffmpeg
from app.models import GenerationJob
from app.providers import deepgram, registry
from app.providers.deepgram import DeepgramTranscription, parse_response
from app.services import clips
from tests.conftest import make_user
from tests.test_infra_phase4 import API, CLIP_OPTS, _clips, _clips_project


def _w(word, start, end, punct=None):
    return {"word": word, "start": start, "end": end, "confidence": 0.99, "punctuated_word": punct or word}


BODY = {
    "metadata": {"request_id": "req-1", "duration": 120.0},
    "results": {
        "channels": [{"alternatives": [{"transcript": "olá mundo", "words": []}]}],
        "utterances": [
            {"start": 1.0, "end": 2.4, "confidence": 0.9, "channel": 0, "transcript": "Olá, mundo.", "id": "u1",
             "words": [_w("olá", 1.0, 1.5, "Olá,"), _w("mundo", 1.6, 2.4, "mundo.")]},
            {"start": 12.0, "end": 14.0, "confidence": 0.9, "channel": 0, "transcript": "Segundo trecho", "id": "u2",
             "words": [_w("segundo", 12.0, 12.8, "Segundo"), _w("trecho", 13.0, 14.0)]},
        ],
    },
}


@pytest.fixture
def dg(monkeypatch, tmp_path):
    s = get_settings()
    monkeypatch.setattr(s, "DEEPGRAM_API_KEY", "dg-test-key")
    monkeypatch.setattr(s, "USD_BRL_RATE", 5.5)
    monkeypatch.setattr(deepgram.time, "sleep", lambda *_: None)
    monkeypatch.setattr(ffmpeg, "extract_audio", lambda src, out: Path(out).write_bytes(b"ID3-audio"))
    media = tmp_path / "source.mp4"
    media.write_bytes(b"video")
    return str(media)


def _provider(handler):
    calls = []

    def wrapped(request):
        calls.append(request)
        return handler(request, len(calls))

    return DeepgramTranscription(transport=httpx.MockTransport(wrapped)), calls


# ---------------------------------------------------------------- resposta
def test_utterances_become_segments_with_word_timings():
    segs, duration = parse_response(BODY)
    assert duration == 120.0
    assert segs[0] == {"start": 1.0, "end": 2.4, "text": "Olá, mundo.", "words": [
        {"start": 1.0, "end": 1.5, "text": "Olá,"}, {"start": 1.6, "end": 2.4, "text": "mundo."}]}
    assert segs[1]["text"] == "Segundo trecho" and len(segs[1]["words"]) == 2


def test_without_utterances_words_are_grouped_by_pause_and_sentence_end():
    words = [_w("a", 0, 0.3), _w("b", 0.4, 0.7, "b."), _w("c", 0.8, 1.0), _w("d", 3.0, 3.2)]
    segs, _ = parse_response({"results": {"channels": [{"alternatives": [{"words": words}]}]}})
    assert [s["text"] for s in segs] == ["a b.", "c", "d"]  # fim de frase e pausa acima de 0,8 s
    assert segs[2]["words"] == [{"start": 3.0, "end": 3.2, "text": "d"}]


# ---------------------------------------------------------------- requisição e custo
def test_request_follows_documented_api_and_records_cost_in_reais(dg):
    p, calls = _provider(lambda req, n: httpx.Response(200, json=BODY))
    r = p.transcribe(media_path=dg, duration_seconds=118, language="pt-BR")
    req = calls[0]
    assert req.method == "POST" and str(req.url).startswith(deepgram.API_URL)
    assert dict(req.url.params) == {"model": "nova-3", "language": "pt-BR", "smart_format": "true", "utterances": "true"}
    assert req.headers["Authorization"] == "Token dg-test-key" and req.headers["Content-Type"] == "audio/mpeg"
    assert req.content == b"ID3-audio"  # só o áudio extraído é enviado, nunca o vídeo
    assert not r.is_mock and r.provider == "deepgram" and len(r.data["segments"]) == 2
    assert r.cost_cents == pytest.approx(120 / 60 * 0.0043 * 5.5 * 100)  # duração cobrada pelo Deepgram
    assert not Path(dg).with_suffix(".transcribe.mp3").exists()  # áudio temporário removido


def test_missing_key_means_not_configured(monkeypatch, dg):
    monkeypatch.setattr(get_settings(), "DEEPGRAM_API_KEY", None)
    p, calls = _provider(lambda req, n: httpx.Response(200, json=BODY))
    assert p.configured() is False
    with pytest.raises(ProviderNotConfigured):
        p.transcribe(media_path=dg, duration_seconds=10, language="pt-BR")
    assert not calls


# ---------------------------------------------------------------- erros e novas tentativas
def test_rate_limit_and_unavailable_are_retried(dg):
    p, calls = _provider(lambda req, n: httpx.Response(429 if n == 1 else 503 if n == 2 else 200, json=BODY))
    assert len(p.transcribe(media_path=dg, duration_seconds=10, language="pt-BR").data["segments"]) == 2
    assert len(calls) == 3


@pytest.mark.parametrize("exc", [httpx.ConnectError, httpx.ConnectTimeout])
def test_connection_failure_is_retried_then_reported(dg, exc):
    def handler(req, n):
        raise exc("sem rede", request=req)

    p, calls = _provider(handler)
    with pytest.raises(ProviderError, match="conexão"):
        p.transcribe(media_path=dg, duration_seconds=10, language="pt-BR")
    assert len(calls) == deepgram.ATTEMPTS


@pytest.mark.parametrize("status,match", [(401, "chave"), (403, "chave"), (504, "10 minutos"), (400, "HTTP 400")])
def test_errors_are_not_retried(dg, status, match):
    p, calls = _provider(lambda req, n: httpx.Response(status, json={"err_msg": "x"}))
    with pytest.raises(ProviderError, match=match):
        p.transcribe(media_path=dg, duration_seconds=10, language="pt-BR")
    assert len(calls) == 1  # o áudio pode ter sido processado (e cobrado): nunca reenvia


def test_timeout_after_upload_is_not_retried(dg):
    def handler(req, n):
        raise httpx.ReadTimeout("lento", request=req)

    p, calls = _provider(handler)
    with pytest.raises(ProviderError, match="tempo limite"):
        p.transcribe(media_path=dg, duration_seconds=10, language="pt-BR")
    assert len(calls) == 1


def test_malformed_response_is_a_provider_error(dg):
    bad = {"results": {"utterances": [{"transcript": "sem tempos"}]}}  # sem start/end
    p, calls = _provider(lambda req, n: httpx.Response(200, json=bad))
    with pytest.raises(ProviderError, match="formato"):
        p.transcribe(media_path=dg, duration_seconds=10, language="pt-BR")


def test_invalid_audio_fails_before_calling_deepgram(monkeypatch, dg):
    from app.core.errors import RenderError

    def broken(src, out):
        raise RenderError("FFmpeg falhou: Invalid data found when processing input")

    monkeypatch.setattr(ffmpeg, "extract_audio", broken)
    p, calls = _provider(lambda req, n: httpx.Response(200, json=BODY))
    with pytest.raises(RenderError):
        p.transcribe(media_path=dg, duration_seconds=10, language="pt-BR")
    assert not calls


def test_utterances_without_words_fall_back_to_plain_subtitles(tmp_path):
    body = {"results": {"utterances": [{"start": 0.0, "end": 2.0, "transcript": "Oi"}]}}
    segs, _ = parse_response(body)
    assert segs == [{"start": 0.0, "end": 2.0, "text": "Oi", "words": []}]
    assert clips._clip_segments(segs, 0, 5) == [{"start": 0, "end": 2.0, "text": "Oi"}]  # sem palavras: SRT comum


# ---------------------------------------------------------------- configuração
def test_registry_selects_deepgram(monkeypatch):
    monkeypatch.setattr(get_settings(), "TRANSCRIPTION_PROVIDER", "deepgram")
    registry.get_transcription.cache_clear()
    try:
        assert isinstance(registry.get_transcription(), DeepgramTranscription)
    finally:
        registry.get_transcription.cache_clear()


def test_production_requires_deepgram_key_and_exchange_rate():
    base = dict(_env_file=None, ENV="production", TRANSCRIPTION_PROVIDER="deepgram")
    errors = " ".join(Settings(**base).production_errors())
    assert "DEEPGRAM_API_KEY" in errors and "USD_BRL_RATE" in errors
    ok = " ".join(Settings(**base, DEEPGRAM_API_KEY="k", USD_BRL_RATE=5.5).production_errors())
    assert "DEEPGRAM_API_KEY" not in ok and "USD_BRL_RATE" not in ok


# ---------------------------------------------------------------- legenda karaokê
def test_karaoke_subtitle_lights_each_word_when_spoken(tmp_path):
    out = tmp_path / "k.ass"
    ffmpeg.write_ass_karaoke([{"start": 0, "end": 2, "text": "x", "words": [
        {"start": 0.5, "end": 0.9, "text": "Olá,"}, {"start": 1.2, "end": 1.8, "text": "{mundo}"}]}], str(out))
    text = out.read_text(encoding="utf-8")
    assert "SecondaryColour" in text and "PlayResY: 288" in text
    assert r"Dialogue: 0,0:00:00.50,0:00:01.80,Default,,0,0,0,,{\k70}Olá, {\k60}mundo" in text  # chaves removidas


def test_clip_segments_keep_words_relative_to_the_cut():
    segs = clips._clip_segments(parse_response(BODY)[0], 10.0, 20.0)
    assert segs == [{"start": 2.0, "end": 4.0, "text": "Segundo trecho", "words": [
        {"start": 2.0, "end": 2.8, "text": "Segundo"}, {"start": 3.0, "end": 4.0, "text": "trecho"}]}]


# ---------------------------------------------------------------- fluxo completo do AI Clips
def _live_clips(monkeypatch, dg, body):
    p, calls = _provider(lambda req, n: httpx.Response(200, json=body))
    monkeypatch.setattr(registry, "get_transcription", lambda: p)
    monkeypatch.setattr(ffmpeg, "available", lambda: True)
    subs = []

    def cut(src, out, start, end, aspect, reframe_x=0.5, srt_path=None, caption_style="bold", watermark=None):
        subs.append(Path(srt_path).read_text(encoding="utf-8") if srt_path else None)
        Path(out).write_bytes(b"mp4")

    monkeypatch.setattr(ffmpeg, "cut_clip", cut)
    return calls, subs


def test_clips_job_uses_real_transcription_with_karaoke_and_cost(client, monkeypatch, dg):
    _, h = make_user(balance=200)
    pid = _clips_project(client, h)  # upload antes de simular o FFmpeg (ffprobe real indisponível nos testes)
    calls, subs = _live_clips(monkeypatch, dg, BODY)
    job = client.post(f"{API}/clips/projects/{pid}/process",
                      json={**CLIP_OPTS, "caption_style": "karaoke"}, headers=h).json()
    assert job["status"] == "succeeded", job
    assert len(calls) == 1 and _clips(client, h, pid)
    ass = next(s for s in subs if s and r"{\k" in s)  # legenda palavra a palavra com os tempos reais do Deepgram
    assert r"Dialogue: 0,0:00:01.00,0:00:02.40,Default,,0,0,0,,{\k60}Olá, {\k80}mundo." in ass
    with SessionLocal() as db:
        j = db.get(GenerationJob, uuid.UUID(job["id"]))
        assert j.provider_cost_cents >= 5  # 2 min a US$ 0,0043 × 5,5 = 4,73 centavos, arredondado para cima
        log = next(entry for entry in j.logs if entry.get("stage") == "transcribe" and entry.get("data"))
        assert log["data"]["provider"] == "deepgram" and log["data"]["mode"] == "live"


def test_clips_job_without_speech_fails_without_calling_the_llm(client, monkeypatch, dg):
    empty = {"metadata": {"duration": 30.0}, "results": {"channels": [{"alternatives": [{"words": []}]}], "utterances": []}}
    _, h = make_user(balance=200)
    pid = _clips_project(client, h)
    _live_clips(monkeypatch, dg, empty)
    llm_calls = []
    monkeypatch.setattr(type(registry.get_llm()), "detect_moments", lambda self, **kw: llm_calls.append(kw))
    job = client.post(f"{API}/clips/projects/{pid}/process", json=CLIP_OPTS, headers=h).json()
    assert job["status"] == "failed" and "fala" in json.dumps(job, ensure_ascii=False)
    assert not llm_calls
    with SessionLocal() as db:
        assert db.get(GenerationJob, uuid.UUID(job["id"])).provider_cost_cents >= 1  # custo do Deepgram mantido


def test_transcription_failure_after_reservation_refunds_everything(client, monkeypatch, dg):
    _, h = make_user(balance=200)
    pid = _clips_project(client, h)
    p, calls = _provider(lambda req, n: httpx.Response(401, json={"err_msg": "invalid credentials"}))
    monkeypatch.setattr(registry, "get_transcription", lambda: p)
    monkeypatch.setattr(ffmpeg, "available", lambda: True)
    bal = client.get(f"{API}/credits/wallet", headers=h).json()["balance"]
    job = client.post(f"{API}/clips/projects/{pid}/process", json=CLIP_OPTS, headers=h).json()
    assert job["status"] == "failed" and len(calls) == 1
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == bal  # reembolso integral
    assert "dg-test-key" not in json.dumps(job)  # a chave nunca aparece no erro do job
    with SessionLocal() as db:
        j = db.get(GenerationJob, uuid.UUID(job["id"]))
        assert j.failure_kind == "technical" and "dg-test-key" not in json.dumps(j.logs)


def test_unconfigured_deepgram_blocks_before_charging(client, monkeypatch, dg):
    monkeypatch.setattr(get_settings(), "DEEPGRAM_API_KEY", None)
    monkeypatch.setattr(registry, "get_transcription", lambda: DeepgramTranscription())
    _, h = make_user(balance=200)
    pid = _clips_project(client, h)
    r = client.post(f"{API}/clips/projects/{pid}/process", json=CLIP_OPTS, headers=h)
    assert r.status_code == 503
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == 200
