"""Transcrição pelo Deepgram (API de áudio pré-gravado, documentação oficial):
POST https://api.deepgram.com/v1/listen, cabeçalho "Authorization: Token <chave>", corpo binário do áudio.
Parâmetros: model, language (Nova-3 aceita pt-BR), smart_format e utterances (trechos com as palavras e seus tempos).
Limites documentados: arquivo de até 2 GB e processamento de até 10 min (acima disso, HTTP 504)."""
import os
import time

import httpx

from app.core.config import get_settings
from app.core.errors import ProviderError, ProviderNotConfigured, TechnicalError
from app.media import ffmpeg
from app.providers.base import ProviderResult, TranscriptionProvider

API_URL = "https://api.deepgram.com/v1/listen"
RETRY_STATUS = {429, 502, 503}  # 504 = processamento acima do limite: repetir daria o mesmo resultado
ATTEMPTS = 3
MAX_SEGMENT_SECONDS = 12.0
PAUSE_SECONDS = 0.8


def _word(w: dict) -> dict:
    return {"start": round(float(w["start"]), 3), "end": round(float(w["end"]), 3),
            "text": w.get("punctuated_word") or w.get("word") or ""}


def _from_words(words: list[dict]) -> list[dict]:
    """Sem utterances: agrupa as palavras por pausa, fim de frase ou duração máxima."""
    segs, cur = [], []
    for w in words:
        if cur and (w["start"] - cur[-1]["end"] > PAUSE_SECONDS or w["end"] - cur[0]["start"] > MAX_SEGMENT_SECONDS):
            segs.append(cur)
            cur = []
        cur.append(w)
        if w["text"].endswith((".", "?", "!")):
            segs.append(cur)
            cur = []
    if cur:
        segs.append(cur)
    return [{"start": s[0]["start"], "end": s[-1]["end"], "text": " ".join(w["text"] for w in s), "words": s} for s in segs]


def parse_response(body: dict) -> tuple[list[dict], float]:
    """Resposta do Deepgram → ([{start, end, text, words:[{start, end, text}]}], duração em segundos)."""
    results = body.get("results") or {}
    duration = float((body.get("metadata") or {}).get("duration") or 0)
    segs = []
    for u in results.get("utterances") or []:
        text = (u.get("transcript") or "").strip()
        if text:
            segs.append({"start": round(float(u["start"]), 3), "end": round(float(u["end"]), 3), "text": text,
                         "words": [_word(w) for w in u.get("words") or []]})
    if not segs:
        channels = results.get("channels") or [{}]
        alts = channels[0].get("alternatives") or [{}]
        segs = _from_words([_word(w) for w in alts[0].get("words") or []])
    return segs, duration


class DeepgramTranscription(TranscriptionProvider):
    name = "deepgram"
    is_mock = False

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self._transport = transport  # testes: httpx.MockTransport

    def configured(self) -> bool:
        return bool(get_settings().DEEPGRAM_API_KEY)

    def _cost_cents(self, duration_seconds: float) -> float:
        s = get_settings()
        return duration_seconds / 60 * s.DEEPGRAM_USD_PER_MINUTE * s.USD_BRL_RATE * 100

    def _post(self, audio_path: str, language: str) -> dict:
        s = get_settings()
        params = {"model": s.DEEPGRAM_MODEL, "language": language, "smart_format": "true", "utterances": "true"}
        headers = {"Authorization": f"Token {s.DEEPGRAM_API_KEY}", "Content-Type": "audio/mpeg"}
        timeout = httpx.Timeout(s.DEEPGRAM_TIMEOUT_SECONDS, connect=15)
        with httpx.Client(timeout=timeout, transport=self._transport) as client:
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    with open(audio_path, "rb") as f:
                        r = client.post(API_URL, params=params, headers=headers, content=f)
                except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                    # nada chegou ao Deepgram: repetir não gera cobrança em dobro
                    if attempt < ATTEMPTS:
                        time.sleep(2 * attempt)
                        continue
                    raise ProviderError("Deepgram: falha de conexão", provider=self.name, stage="transcribe") from e
                except httpx.HTTPError as e:
                    # tempo esgotado depois do envio: o áudio pode ter sido processado, então não repete
                    raise ProviderError("Deepgram: sem resposta no tempo limite", provider=self.name, stage="transcribe") from e
                if r.status_code in RETRY_STATUS and attempt < ATTEMPTS:
                    time.sleep(2 * attempt)
                    continue
                if r.status_code in (401, 403):
                    raise ProviderError("Deepgram: chave de API recusada", code="provider_auth", provider=self.name,
                                        stage="transcribe")
                if r.status_code == 504:
                    raise ProviderError("Deepgram: processamento excedeu o limite de 10 minutos", provider=self.name,
                                        stage="transcribe")
                if r.status_code >= 400:
                    raise ProviderError(f"Deepgram: erro HTTP {r.status_code}", provider=self.name, stage="transcribe")
                try:
                    return r.json()
                except ValueError as e:
                    raise ProviderError("Deepgram: resposta inválida", provider=self.name, stage="transcribe") from e
        raise ProviderError("Deepgram: falha após novas tentativas", provider=self.name, stage="transcribe")

    def transcribe(self, *, media_path, duration_seconds, language):
        if not self.configured():
            raise ProviderNotConfigured("Transcrição (Deepgram) aguardando configuração: defina DEEPGRAM_API_KEY")
        if not media_path or not os.path.isfile(media_path):
            raise TechnicalError("Arquivo de mídia indisponível para transcrição", code="render_unavailable",
                                 provider=self.name, stage="transcribe")
        audio = os.path.splitext(media_path)[0] + ".transcribe.mp3"
        try:
            ffmpeg.extract_audio(media_path, audio)
            body = self._post(audio, language or "pt-BR")
        finally:
            if os.path.exists(audio):
                os.remove(audio)
        try:
            segments, billed = parse_response(body)
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            raise ProviderError("Deepgram: resposta fora do formato documentado", provider=self.name, stage="transcribe") from e
        # sem fala: segmentos vazios (o serviço decide; o custo já gasto continua registrado)
        return ProviderResult(provider=self.name, is_mock=False, data={"segments": segments},
                              cost_cents=self._cost_cents(billed or duration_seconds or 0))
