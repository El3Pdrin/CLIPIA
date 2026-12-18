"""Narração pelo Amazon Polly, motor Neural (API SynthesizeSpeech via boto3, documentação oficial).
Limite documentado: 3.000 caracteres cobrados por requisição; a resposta traz o áudio (AudioStream) e os caracteres
cobrados (RequestCharacters). Vozes Neural conforme a tabela oficial "Available voices" (12/2026). Os motores Neural
não existem em sa-east-1: a região padrão é us-east-1."""
import os
import re
import unicodedata

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from app.core.config import get_settings
from app.core.errors import ProviderError, ProviderNotConfigured
from app.providers.base import ProviderResult, TTSProvider

ENGINE = "neural"
SAMPLE_RATE = "24000"
MAX_CHARS = 2800  # abaixo dos 3.000 caracteres cobrados por requisição
AUTH_ERRORS = {"UnrecognizedClientException", "InvalidSignatureException", "AccessDeniedException",
               "SignatureDoesNotMatch", "InvalidClientTokenId", "ExpiredTokenException"}

# Vozes Neural por idioma (id do Polly, nome exibido, gênero). A primeira de cada idioma é a padrão.
VOICES = {
    "pt-BR": [("Camila", "Camila", "F"), ("Vitoria", "Vitória", "F"), ("Thiago", "Thiago", "M")],
    "pt-PT": [("Ines", "Inês", "F")],
    "en-US": [("Joanna", "Joanna", "F"), ("Danielle", "Danielle", "F"), ("Ruth", "Ruth", "F"),
              ("Matthew", "Matthew", "M"), ("Gregory", "Gregory", "M"), ("Stephen", "Stephen", "M")],
    "es-ES": [("Lucia", "Lucía", "F"), ("Sergio", "Sergio", "M")],
    "es-MX": [("Mia", "Mia", "F"), ("Andres", "Andrés", "M")],
    "es-US": [("Lupe", "Lupe", "F"), ("Pedro", "Pedro", "M")],
}
_LANG_ALIASES = {"pt": "pt-BR", "en": "en-US", "es": "es-ES"}
_MALE = ("mascul", "homem", "male", "hombre")
_FEMALE = ("femin", "mulher", "female", "woman", "mujer")


def _plain(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def normalize_language(language: str | None) -> str | None:
    lang = (language or "pt-BR").strip()
    if lang in VOICES:
        return lang
    return _LANG_ALIASES.get(lang.split("-")[0].lower()) if "-" not in lang else None


def resolve_voice(voice: str | None, language: str | None) -> str | None:
    """Voz do Polly para o valor salvo no CLIPIA: id do catálogo, ou descrição livre antiga ("feminina, calma"),
    que escolhe a primeira voz do gênero citado; sem indicação, a voz padrão do idioma."""
    lang = normalize_language(language)
    if not lang:
        return None
    options = VOICES[lang]
    text = _plain(voice or "")
    for vid, label, _ in options:
        if re.search(rf"\b({vid.lower()}|{_plain(label)})\b", text):
            return vid
    # "female" contém "male": o feminino é testado primeiro
    if any(k in text for k in _FEMALE):
        return next(v for v, _, g in options if g == "F")
    if any(k in text for k in _MALE):
        return next((v for v, _, g in options if g == "M"), options[0][0])
    return options[0][0]


def split_text(text: str, limit: int = MAX_CHARS) -> list[str]:
    """Divide em frases sem passar do limite por requisição (frase gigante: corta em palavras)."""
    parts, cur = [], ""
    for sentence in re.split(r"(?<=[.!?…])\s+", text.strip()):
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if cur and len(cur) + 1 + len(sentence) > limit:
            parts.append(cur)
            cur = sentence
        else:
            cur = f"{cur} {sentence}".strip()
    if cur:
        parts.append(cur)
    return [p for p in parts if p]


class PollyTTS(TTSProvider):
    name = "polly"
    is_mock = False
    label = "Provedor de voz (Amazon Polly)"

    def __init__(self, client=None):
        self._client = client  # testes: cliente com botocore Stubber

    def configured(self) -> bool:
        s = get_settings()
        return bool(s.POLLY_ACCESS_KEY_ID and s.POLLY_SECRET_ACCESS_KEY)

    def supports_language(self, language: str | None) -> bool:
        return normalize_language(language) is not None

    def voices(self, language: str | None) -> list[dict]:
        lang = normalize_language(language)
        return [{"id": v, "name": n, "gender": g} for v, n, g in VOICES.get(lang or "", [])]

    def _get_client(self):
        if self._client is None:
            s = get_settings()
            self._client = boto3.client(
                "polly", region_name=s.POLLY_REGION, aws_access_key_id=s.POLLY_ACCESS_KEY_ID,
                aws_secret_access_key=s.POLLY_SECRET_ACCESS_KEY,
                config=Config(retries={"mode": "standard", "max_attempts": 3}, connect_timeout=10, read_timeout=60))
        return self._client

    def _cost_cents(self, characters: int) -> float:
        s = get_settings()
        return characters / 1_000_000 * s.POLLY_USD_PER_MILLION_CHARS * s.USD_BRL_RATE * 100

    def synthesize(self, *, text, voice, language, out_path, duration_hint):
        if not self.configured():
            raise ProviderNotConfigured("Voz (Amazon Polly) aguardando configuração: defina POLLY_ACCESS_KEY_ID e POLLY_SECRET_ACCESS_KEY")
        voice_id = resolve_voice(voice, language)
        if voice_id is None:
            raise ProviderError(f"Amazon Polly: idioma sem voz Neural ({language})", code="tts_language", provider=self.name,
                                stage="voice")
        chunks = split_text(text or "")
        if not chunks:
            return ProviderResult(provider=self.name, is_mock=False, data={"silent": True, "voice": voice_id})
        client, billed = self._get_client(), 0
        ok = False
        try:
            with open(out_path, "wb") as f:
                for chunk in chunks:
                    r = client.synthesize_speech(Engine=ENGINE, OutputFormat="mp3", SampleRate=SAMPLE_RATE, Text=chunk,
                                                 TextType="text", VoiceId=voice_id)
                    f.write(r["AudioStream"].read())  # quadros MP3 no mesmo formato: concatenação direta
                    billed += int(r.get("RequestCharacters") or len(chunk))
            ok = True
        except NoCredentialsError as e:
            raise ProviderError("Amazon Polly: credenciais ausentes", code="provider_auth", provider=self.name, stage="voice") from e
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "")
            if code in AUTH_ERRORS:
                raise ProviderError("Amazon Polly: credenciais recusadas", code="provider_auth", provider=self.name,
                                    stage="voice") from e
            raise ProviderError(f"Amazon Polly: {code or 'erro'}", provider=self.name, stage="voice") from e
        except BotoCoreError as e:
            raise ProviderError("Amazon Polly: falha de comunicação", provider=self.name, stage="voice") from e
        finally:
            if not ok and os.path.exists(out_path):
                os.remove(out_path)  # áudio incompleto nunca é usado
        if not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
            raise ProviderError("Amazon Polly: áudio vazio", provider=self.name, stage="voice")
        return ProviderResult(provider=self.name, is_mock=False, data={"voice": voice_id, "characters": billed},
                              cost_cents=self._cost_cents(billed))
