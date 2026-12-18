"""Imagens pelo Gemini API, modelo Nano Banana (Interactions API, documentação oficial):
POST https://generativelanguage.googleapis.com/v1beta/interactions, cabeçalhos "x-goog-api-key" e "Api-Revision".
Corpo: model, input = [{"type": "text"}, {"type": "image", "mime_type", "data" (base64)}...], response_format =
{"type": "image", "mime_type", "aspect_ratio", "image_size", "delivery"} e store=false (nada fica guardado no Google).
Resposta: steps[] com type "model_output" e content[] com {"type": "image", "mime_type", "data"}; custo em usage.
Nano Banana 2.1/3 mantêm a semelhança de até 4 personagens por imagem de referência."""
import base64
import io
import os
import time

import httpx

from app.core.config import get_settings
from app.core.errors import ProviderError, ProviderNotConfigured
from app.providers.base import ImageProvider, ProviderResult

API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
ASPECTS = {"1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9", "1:8", "8:1", "1:4", "4:1"}
SIZES = {"512", "1K", "2K", "4K", "8K"}
FALLBACK_OUTPUT_TOKENS = {"1K": 1120, "2K": 1680}  # tabela de preços: 1K = US$0,0336, 2K = US$0,0504
MAX_REFERENCES = 4  # semelhança de personagens documentada para Nano Banana 2.1/3
REF_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
RETRY_STATUS = {429, 500, 503}
NO_RETRY_CODES = {"quota_exceeded"}  # cota diária: repetir não resolve
BLOCKED_CODES = {"safety", "recitation", "language", "prohibited_content", "spii", "blocklist", "image_safety",
                 "image_prohibited_content", "image_recitation", "image_other", "content_blocked"}
ATTEMPTS = 3
STAGE = "images"


def _error_code(body) -> str:
    err = body.get("error") if isinstance(body, dict) else None
    return str(err.get("code") or "") if isinstance(err, dict) else ""


def extract_image(body: dict) -> tuple[bytes, str] | None:
    """Última imagem gerada (mesma regra da propriedade output_image dos SDKs oficiais)."""
    found = None
    for step in body.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for c in step.get("content") or []:
            if isinstance(c, dict) and c.get("type") == "image" and c.get("data"):
                found = c
    if not found:
        return None
    try:
        return base64.b64decode(found["data"], validate=True), str(found.get("mime_type") or "")
    except (ValueError, TypeError):
        return None


def usage_cost_usd(usage: dict) -> float | None:
    """Tarifa por token: entrada (texto/imagem), saída de imagem e saída de texto + raciocínio."""
    if not isinstance(usage, dict) or not usage:
        return None
    s = get_settings()
    try:
        image_out = sum(int(m.get("tokens") or 0) for m in usage.get("output_tokens_by_modality") or []
                        if isinstance(m, dict) and m.get("modality") == "image")
        total_out = int(usage.get("total_output_tokens") or 0)
        text_out = max(0, total_out - image_out) + int(usage.get("total_thought_tokens") or 0)
        inp = int(usage.get("total_input_tokens") or 0)
    except (TypeError, ValueError):
        return None
    if not (inp or total_out):
        return None
    return (inp * s.GEMINI_USD_PER_MILLION_INPUT + image_out * s.GEMINI_USD_PER_MILLION_OUTPUT_IMAGE
            + text_out * s.GEMINI_USD_PER_MILLION_OUTPUT_TEXT) / 1e6


def _reference(path: str) -> dict:
    mime = REF_TYPES.get(os.path.splitext(path)[1].lower())
    if not mime:
        raise ProviderError("Imagem de referência em formato não suportado", code="image_reference", stage=STAGE)
    with open(path, "rb") as f:
        return {"type": "image", "mime_type": mime, "data": base64.b64encode(f.read()).decode()}


class GeminiImage(ImageProvider):
    name = "gemini-image"
    label = "Imagens (Nano Banana)"
    is_mock = False

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self._transport = transport  # testes: httpx.MockTransport

    def configured(self) -> bool:
        return bool(get_settings().GEMINI_API_KEY)

    def _fail(self, message: str, code: str | None = None) -> ProviderError:
        return ProviderError(message, code=code, provider=self.name, stage=STAGE)

    def _post(self, payload: dict) -> dict:
        s = get_settings()
        headers = {"x-goog-api-key": s.GEMINI_API_KEY, "Content-Type": "application/json",
                   "Api-Revision": s.GEMINI_API_REVISION}
        timeout = httpx.Timeout(s.GEMINI_IMAGE_TIMEOUT_SECONDS, connect=15)
        with httpx.Client(timeout=timeout, transport=self._transport) as client:
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    r = client.post(API_URL, json=payload, headers=headers)
                except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                    # nada chegou ao Google: repetir não gera cobrança em dobro
                    if attempt < ATTEMPTS:
                        time.sleep(2 * attempt)
                        continue
                    raise self._fail("Gemini: falha de conexão") from e
                except httpx.HTTPError as e:
                    # tempo esgotado depois do envio: a imagem pode ter sido gerada e cobrada, então não repete
                    raise self._fail("Gemini: sem resposta no tempo limite") from e
                try:
                    body = r.json()
                except ValueError:
                    body = {}
                code = _error_code(body)
                if r.status_code in RETRY_STATUS and code not in NO_RETRY_CODES and attempt < ATTEMPTS:
                    time.sleep(2 * attempt)
                    continue
                if code in BLOCKED_CODES:
                    raise self._fail("O provedor de imagens recusou esta descrição pelas regras de conteúdo. "
                                     "Ajuste a descrição da cena e tente de novo.", "content_policy")
                if r.status_code in (401, 403):
                    raise self._fail("Gemini: chave de API recusada", "provider_auth")
                if r.status_code == 402:
                    raise self._fail("Gemini: saldo pré-pago esgotado na conta do provedor", "provider_billing")
                if r.status_code >= 400:
                    raise self._fail(f"Gemini: erro HTTP {r.status_code}" + (f" ({code})" if code else ""))
                if not isinstance(body, dict) or not body:
                    raise self._fail("Gemini: resposta inválida")
                return body
        raise self._fail("Gemini: falha após novas tentativas")

    def generate_image(self, *, prompt, aspect, out_path, label, references=None):
        s = get_settings()
        if not self.configured():
            raise ProviderNotConfigured("Imagens (Nano Banana) aguardando configuração: defina GEMINI_API_KEY")
        if aspect not in ASPECTS:
            raise self._fail(f"Proporção de imagem não suportada: {aspect}", "image_aspect")
        if s.GEMINI_IMAGE_SIZE not in SIZES:
            raise self._fail(f"GEMINI_IMAGE_SIZE inválido: {s.GEMINI_IMAGE_SIZE}", "image_size")
        refs = [(name, p) for name, p in (references or []) if p and os.path.isfile(p)][:MAX_REFERENCES]
        parts = [{"type": "text", "text": prompt}]
        for name, p in refs:  # o nome antes de cada imagem diz ao modelo a quem ela pertence (cenas com vários personagens)
            parts += [{"type": "text", "text": f'Reference image of the character "{name}":'}, _reference(p)]
        payload = {
            "model": s.GEMINI_IMAGE_MODEL,
            "input": parts,
            "response_format": {"type": "image", "mime_type": "image/png", "aspect_ratio": aspect,
                                "image_size": s.GEMINI_IMAGE_SIZE, "delivery": "inline"},
            "store": False,
        }
        body = self._post(payload)
        usd = usage_cost_usd(body.get("usage"))
        img = extract_image(body)
        if img is None:
            if _error_code(body) in BLOCKED_CODES:
                raise self._fail("O provedor de imagens recusou esta descrição pelas regras de conteúdo. "
                                 "Ajuste a descrição da cena e tente de novo.", "content_policy")
            raise self._fail(f"Gemini: nenhuma imagem retornada (status {body.get('status') or 'desconhecido'})", "no_image")
        from PIL import Image, UnidentifiedImageError

        try:  # valida a imagem e grava sempre PNG (o pipeline armazena image/png)
            with Image.open(io.BytesIO(img[0])) as im:
                im.load()
                (im if im.mode in ("RGB", "RGBA") else im.convert("RGB")).save(out_path, "PNG")
        except (UnidentifiedImageError, OSError) as e:
            if os.path.exists(out_path):
                os.remove(out_path)
            raise self._fail("Gemini: imagem retornada em formato inválido") from e
        if usd is None:  # sem usage na resposta: tokens de saída documentados para o tamanho pedido
            usd = FALLBACK_OUTPUT_TOKENS.get(s.GEMINI_IMAGE_SIZE, 0) * s.GEMINI_USD_PER_MILLION_OUTPUT_IMAGE / 1e6
        cost = usd * s.USD_BRL_RATE * 100
        # "image_usage" (e não "usage"): add_cost precifica "usage" como tokens de LLM e contaria em dobro
        return ProviderResult(provider=self.name, is_mock=False, cost_cents=cost,
                              data={"model": s.GEMINI_IMAGE_MODEL, "references": len(refs), "image_usage": body.get("usage") or {}})
