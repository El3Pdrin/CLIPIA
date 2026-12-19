"""Fábrica de provedores selecionados por env (AI_PROVIDER_MODE, *_PROVIDER)."""
from functools import lru_cache

from app.core.config import get_settings
from app.media import ffmpeg
from app.providers import llm, media_ai, media_import, payment, storage

_LABELS = {
    "llm": "Roteiro (LLM)",
    "image": "Imagens",
    "animation": "Animação",
    "tts": "Voz (TTS)",
    "transcription": "Transcrição",
    "storage": "Armazenamento",
    "payment": "Pagamentos",
    "ffmpeg": "Render (FFmpeg)",
    "media_import": "Importação por link",
}


@lru_cache
def get_llm():
    return {"anthropic": llm.AnthropicLLM, "mock": llm.MockLLM}.get(get_settings().provider("llm"), llm.AnthropicLLM)()


@lru_cache
def get_image():
    from app.providers.gemini_image import GeminiImage

    return {"gemini": GeminiImage, "mock": media_ai.MockImage}.get(get_settings().provider("image"), media_ai.NoImage)()


@lru_cache
def get_animation():
    from app.providers.runway import RunwayAnimation

    return {"runway": RunwayAnimation, "mock": media_ai.MockAnimation}.get(get_settings().provider("animation"), media_ai.NoAnimation)()


@lru_cache
def get_tts():
    from app.providers.polly import PollyTTS

    return {"polly": PollyTTS, "mock": media_ai.MockTTS}.get(get_settings().provider("tts"), media_ai.NoTTS)()


@lru_cache
def get_transcription():
    from app.providers.deepgram import DeepgramTranscription

    return {"deepgram": DeepgramTranscription, "mock": media_ai.MockTranscription}.get(get_settings().provider("transcription"), media_ai.NoTranscription)()


@lru_cache
def get_media_import():
    return {"ytdlp": media_import.YtDlpImporter, "mock": media_import.MockImporter}.get(
        get_settings().provider("media_import"), media_import.NoImporter)()


@lru_cache
def get_storage():
    return storage.R2Storage() if get_settings().STORAGE_PROVIDER == "r2" else storage.LocalStorage()


@lru_cache
def get_payment():
    p = get_settings().PAYMENT_PROVIDER
    if p == "asaas":
        from app.providers.asaas import AsaasProvider

        return AsaasProvider()
    return payment.MercadoPagoProvider() if p == "mercadopago" else payment.MockPaymentProvider()


def status() -> dict:
    items = {
        "llm": get_llm(),
        "image": get_image(),
        "animation": get_animation(),
        "tts": get_tts(),
        "transcription": get_transcription(),
        "storage": get_storage(),
        "payment": get_payment(),
        "media_import": get_media_import(),
    }
    out = {
        k: {
            "provider": p.name,
            "mode": "mock" if p.is_mock else "live",
            "configured": p.configured(),
            "label": _LABELS[k],
        }
        for k, p in items.items()
    }
    out["ffmpeg"] = {
        "provider": "ffmpeg",
        "mode": "live",
        "configured": ffmpeg.available(),
        "label": _LABELS["ffmpeg"],
    }
    return out


def assert_tts_language(language: str | None) -> None:
    """Idioma sem voz no provedor de narração: recusa ANTES de cobrar (o job falharia depois da reserva)."""
    from app.core.errors import UserInputError

    if not get_tts().supports_language(language):
        raise UserInputError(f"Narração indisponível no idioma {language}: escolha outro idioma.", code="tts_language")


def assert_enabled(db, *kinds: str) -> None:
    """Provedores desativados pelo admin bloqueiam a operação ANTES de qualquer cobrança."""
    from sqlalchemy import select

    from app.core.errors import ProviderNotConfigured
    from app.models import ProviderConfig

    off = db.scalars(select(ProviderConfig.kind).where(ProviderConfig.kind.in_(kinds), ProviderConfig.enabled.is_(False))).all()
    if off:
        raise ProviderNotConfigured(f"{_LABELS.get(off[0], off[0])} temporariamente desativado pelo administrador")
