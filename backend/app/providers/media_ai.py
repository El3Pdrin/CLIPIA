"""Imagem, animação, TTS e transcrição.

Nenhuma integração real foi inventada: os provedores reais devem ser
implementados como subclasses seguindo a documentação oficial do fornecedor
escolhido (ver docs/AI_PROVIDERS.md). Sem implementação => NotConfigured.
"""
from app.core.errors import ProviderNotConfigured
from app.providers.base import AnimationProvider, ImageProvider, ProviderResult, TranscriptionProvider, TTSProvider

_SIZES = {"9:16": (720, 1280), "1:1": (1080, 1080), "16:9": (1280, 720)}


class MockImage(ImageProvider):
    name = "mock-image"
    is_mock = True

    def generate_image(self, *, prompt, aspect, out_path, label, references=None):
        from PIL import Image, ImageDraw

        w, h = _SIZES.get(aspect, (720, 1280))
        seed = sum(map(ord, prompt)) % 360
        img = Image.new("RGB", (w, h), (9, 9, 11))
        d = ImageDraw.Draw(img)
        for y in range(h):  # gradiente roxo discreto
            t = y / h
            d.line([(0, y), (w, y)], fill=(int(24 + 100 * t), int(21 + 10 * t), int(31 + (seed % 120) * t)))
        d.rectangle([20, 20, w - 20, 110], outline=(124, 58, 237), width=4)
        d.text((40, 40), "MOCK - imagem de demonstracao", fill=(250, 250, 250))
        d.text((40, 70), label[:60], fill=(196, 181, 253))
        y = 160
        for i in range(0, min(len(prompt), 600), 48):
            d.text((40, y), prompt[i : i + 48], fill=(161, 161, 170))
            y += 22
        img.save(out_path, "PNG")
        return ProviderResult(provider=self.name, is_mock=True, data={"references": len(references or [])})


class MockAnimation(AnimationProvider):
    name = "mock-animation"
    is_mock = True

    def animate(self, *, image_path, duration_seconds, aspect, out_path, prompt=None, seed=None, on_task=None):
        # Não gera animação de IA: o render aplica zoom simples (Ken Burns) na imagem.
        return ProviderResult(provider=self.name, is_mock=True, data={"strategy": "kenburns"})


class MockTTS(TTSProvider):
    name = "mock-tts"
    is_mock = True

    def synthesize(self, *, text, voice, language, out_path, duration_hint):
        # Sem voz sintética: o render usa áudio silencioso e legenda com a narração.
        return ProviderResult(provider=self.name, is_mock=True, data={"silent": True})


class MockTranscription(TranscriptionProvider):
    name = "mock-transcription"
    is_mock = True

    def transcribe(self, *, media_path, duration_seconds, language):
        segs, t, i = [], 0.0, 0
        total = duration_seconds or 60
        while t < total:
            end = min(total, t + 5)
            segs.append({"start": round(t, 2), "end": round(end, 2), "text": f"[MOCK] trecho {i + 1} (transcrição simulada)"})
            t, i = end, i + 1
        return ProviderResult(provider=self.name, is_mock=True, data={"segments": segs})


class _NotConfigured:
    name = "none"
    is_mock = False
    label = "provedor"

    def configured(self) -> bool:
        return False

    def _fail(self, *a, **k):
        raise ProviderNotConfigured(f"{self.label} aguardando configuração")


class NoImage(_NotConfigured, ImageProvider):
    label = "Provedor de imagem"
    generate_image = _NotConfigured._fail


class NoAnimation(_NotConfigured, AnimationProvider):
    label = "Provedor de animação"
    animate = _NotConfigured._fail


class NoTTS(_NotConfigured, TTSProvider):
    label = "Provedor de voz (TTS)"
    synthesize = _NotConfigured._fail


class NoTranscription(_NotConfigured, TranscriptionProvider):
    label = "Provedor de transcrição"
    transcribe = _NotConfigured._fail
