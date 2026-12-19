"""Animação pela Runway API (ambiente de desenvolvedor, documentação oficial):
POST https://api.dev.runwayml.com/v1/image_to_video com "Authorization: Bearer" e "X-Runway-Version" → {id}.
GET /v1/tasks/{id} (no máximo a cada 5 s): PENDING | THROTTLED | RUNNING | SUCCEEDED | FAILED | CANCELLED,
com output[] (URLs que expiram em 24-48 h), failure e failureCode. DELETE /v1/tasks/{id} cancela a tarefa.
Sem chave de idempotência: um pedido que chegou à Runway nunca é reenviado (seria cobrado de novo).
Gen-4 Turbo: 5 créditos/s, duração inteira de 2 a 10 s, 1 crédito = US$0,01."""
import base64
import io
import os
import time
from collections.abc import Callable

import httpx

from app.core.config import get_settings
from app.core.errors import ProviderError, ProviderNotConfigured
from app.providers.base import AnimationProvider, ProviderResult

API_BASE = "https://api.dev.runwayml.com"
MODELS = {"gen4_turbo"}  # preço e limites validados na auditoria B4
RATIOS = {"16:9": "1280:720", "9:16": "720:1280", "1:1": "960:960"}
MIN_SECONDS, MAX_SECONDS = 2, 10
POLL_SECONDS = 5  # intervalo mínimo pedido pela documentação
MAX_DATA_URI_BYTES = 5 * 1024 * 1024
MAX_VIDEO_BYTES = 200 * 1024 * 1024
RETRY_CREATE_STATUS = {429}  # limite de taxa: a tarefa não foi criada, repetir é seguro
ATTEMPTS = 3
WAITING = {"PENDING", "THROTTLED"}  # ainda não começou: cancelar não gera cobrança
STAGE = "animation"
# Códigos usados pelo serviço de animação para decidir se o segmento pode ser retomado depois
TIMEOUT_CODE = "animation_timeout"
UNCERTAIN_CODE = "animation_uncertain"  # criação sem resposta: a tarefa pode existir (e ser cobrada)


def ratio(aspect: str) -> str | None:
    return RATIOS.get(aspect)


def duration(seconds: float) -> int:
    return max(MIN_SECONDS, min(MAX_SECONDS, int(-(-float(seconds or 0) // 1))))


def _data_uri(image_path: str) -> str:
    """Imagem da cena em JPEG (data URI aceita até 5 MB)."""
    from PIL import Image

    with Image.open(image_path) as im:
        im = im.convert("RGB")
        for q in (92, 85, 75, 60):
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=q)
            uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
            if len(uri) <= MAX_DATA_URI_BYTES:
                return uri
    raise ProviderError("Runway: imagem da cena grande demais para envio", code="animation_input", provider="runway", stage=STAGE)


def _is_mp4(path: str) -> bool:
    with open(path, "rb") as f:
        head = f.read(12)
    return len(head) == 12 and head[4:8] == b"ftyp"


class RunwayAnimation(AnimationProvider):
    name = "runway"
    label = "Animação (Runway)"
    is_mock = False

    def __init__(self, transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep):
        self._transport = transport  # testes: httpx.MockTransport
        self._sleep = sleep

    def configured(self) -> bool:
        return bool(get_settings().RUNWAY_API_KEY)

    def _fail(self, message: str, code: str | None = None) -> ProviderError:
        return ProviderError(message, code=code, provider=self.name, stage=STAGE)

    def _client(self) -> httpx.Client:
        s = get_settings()
        return httpx.Client(base_url=API_BASE, timeout=httpx.Timeout(60, connect=15), transport=self._transport,
                            headers={"Authorization": f"Bearer {s.RUNWAY_API_KEY}", "X-Runway-Version": s.RUNWAY_API_VERSION})

    def _http_error(self, r: httpx.Response) -> ProviderError:
        if r.status_code in (401, 403):
            return self._fail("Runway: chave de API recusada", "provider_auth")
        try:
            detail = str((r.json() or {}).get("error") or "")[:200]
        except ValueError:
            detail = ""
        return self._fail(f"Runway: erro HTTP {r.status_code}" + (f" ({detail})" if detail else ""))

    def _create(self, client: httpx.Client, payload: dict) -> dict:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                r = client.post("/v1/image_to_video", json=payload)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                if attempt < ATTEMPTS:  # nada chegou à Runway: repetir não gera cobrança em dobro
                    self._sleep(2 * attempt)
                    continue
                raise self._fail("Runway: falha de conexão") from e
            except httpx.HTTPError as e:  # o pedido pode ter sido aceito: não reenvia
                raise self._fail("Runway: sem resposta ao criar a animação", UNCERTAIN_CODE) from e
            if r.status_code in RETRY_CREATE_STATUS and attempt < ATTEMPTS:
                self._sleep(POLL_SECONDS * attempt)
                continue
            if r.status_code >= 400:
                raise self._http_error(r)
            try:
                body = r.json()
            except ValueError:
                body = None
            if not isinstance(body, dict) or not body.get("id"):
                raise self._fail("Runway: resposta inválida ao criar a animação")
            return body
        raise self._fail("Runway: limite de requisições atingido")

    def cancel(self, task_id: str) -> bool:
        """Cancela a tarefa (sem cobrança enquanto ainda não começou a rodar)."""
        try:
            with self._client() as client:
                r = client.delete(f"/v1/tasks/{task_id}")
            return r.status_code < 400 or r.status_code == 404
        except httpx.HTTPError:
            return False

    def estimated_cost_cents(self, seconds: int) -> float:
        """Custo pela tabela do modelo (créditos Runway por segundo), em centavos de real."""
        s = get_settings()
        return seconds * s.RUNWAY_CREDITS_PER_SECOND * s.RUNWAY_USD_PER_CREDIT * s.USD_BRL_RATE * 100

    def _poll(self, client: httpx.Client, task_id: str, seconds: int) -> dict:
        deadline = time.monotonic() + get_settings().RUNWAY_TASK_TIMEOUT_SECONDS
        last = None
        while True:
            try:
                r = client.get(f"/v1/tasks/{task_id}")
                if r.status_code in (401, 403):
                    raise self._http_error(r)
                if r.status_code == 404:
                    raise self._fail("Runway: tarefa de animação não encontrada", "animation_failed")
                if r.status_code < 400:
                    body = r.json()
                    if isinstance(body, dict):
                        last = body
            except (httpx.HTTPError, ValueError):
                pass  # consulta é segura de repetir; o prazo total limita as tentativas
            status = str((last or {}).get("status") or "")
            if status == "SUCCEEDED":
                return last
            if status == "FAILED":
                code = str(last.get("failureCode") or "")
                if code.startswith("SAFETY"):
                    err = self._fail("O provedor de animação recusou esta cena pelas regras de conteúdo. "
                                     "Ajuste a descrição da cena e tente de novo.", "content_policy")
                    err.cost_cents = self.estimated_cost_cents(seconds)  # recusa de segurança não é devolvida pela Runway
                    raise err
                raise self._fail("Runway: a animação falhou" + (f" ({code})" if code else ""), "animation_failed")
            if status == "CANCELLED":
                raise self._fail("Runway: a animação foi cancelada", "animation_failed")
            if time.monotonic() >= deadline:
                if status in WAITING or not status:
                    cancelled = self.cancel(task_id)
                    raise self._fail("Runway: a animação não começou no tempo limite"
                                     + (" e foi cancelada" if cancelled else ""), "animation_failed" if cancelled else TIMEOUT_CODE)
                # já em execução: será cobrada de qualquer forma; fica registrada para ser retomada depois
                raise self._fail("Runway: a animação não terminou no tempo limite", TIMEOUT_CODE)
            self._sleep(POLL_SECONDS)

    def _download(self, url: str, out_path: str) -> None:
        try:
            with httpx.Client(timeout=httpx.Timeout(120, connect=15), transport=self._transport, follow_redirects=True) as c:
                with c.stream("GET", url) as r:
                    if r.status_code >= 400:
                        raise self._fail(f"Runway: download do vídeo falhou (HTTP {r.status_code})", "animation_download")
                    size = 0
                    with open(out_path, "wb") as f:
                        for chunk in r.iter_bytes():
                            size += len(chunk)
                            if size > MAX_VIDEO_BYTES:
                                raise self._fail("Runway: vídeo maior que o limite", "animation_download")
                            f.write(chunk)
        except httpx.HTTPError as e:
            raise self._fail("Runway: download do vídeo falhou", "animation_download") from e
        from app.media import ffmpeg

        try:
            ok = _is_mp4(out_path)
            if ok and ffmpeg.available():
                ok = ffmpeg.probe(out_path)["duration"] > 0
        except Exception:  # noqa: BLE001 - arquivo inválido (ou ffprobe com erro) = falha do provedor
            ok = False
        if not ok:
            if os.path.exists(out_path):
                os.remove(out_path)
            raise self._fail("Runway: vídeo retornado em formato inválido", "animation_download")

    def _finish(self, client: httpx.Client, task_id: str, out_path: str, seconds: int, estimated: float | None) -> ProviderResult:
        s = get_settings()
        task = self._poll(client, task_id, seconds)
        urls = [u for u in (task.get("output") or []) if isinstance(u, str) and u.startswith("https://")]
        if not urls:
            raise self._fail("Runway: nenhuma animação retornada", "animation_failed")
        self._download(urls[0], out_path)
        cost = task.get("cost") if isinstance(task.get("cost"), dict) else {}
        credits = cost.get("credits") if isinstance(cost.get("credits"), (int, float)) else None
        if credits is None:  # sem custo na tarefa: estimativa da criação ou tabela do modelo
            credits = estimated if estimated is not None else seconds * s.RUNWAY_CREDITS_PER_SECOND
        cost_cents = float(credits) * s.RUNWAY_USD_PER_CREDIT * s.USD_BRL_RATE * 100
        return ProviderResult(provider=self.name, is_mock=False, cost_cents=cost_cents,
                              data={"model": task.get("model") or s.RUNWAY_VIDEO_MODEL, "task_id": task_id,
                                    "credits": credits, "seconds": seconds})

    def animate(self, *, image_path, duration_seconds, aspect, out_path, prompt=None, seed=None,
                on_task: Callable[[str], None] | None = None):
        s = get_settings()
        if not self.configured():
            raise ProviderNotConfigured("Animação (Runway) aguardando configuração: defina RUNWAY_API_KEY")
        if s.RUNWAY_VIDEO_MODEL not in MODELS:
            raise self._fail(f"RUNWAY_VIDEO_MODEL não suportado: {s.RUNWAY_VIDEO_MODEL}", "animation_model")
        r = ratio(aspect)
        if not r:
            raise self._fail(f"Proporção não suportada pela animação: {aspect}", "animation_aspect")
        seconds = duration(duration_seconds)
        payload = {"model": s.RUNWAY_VIDEO_MODEL, "promptImage": _data_uri(image_path), "ratio": r, "duration": seconds}
        if prompt:
            payload["promptText"] = prompt[:1000]
        if seed is not None:
            payload["seed"] = int(seed) % 4294967296
        with self._client() as client:
            try:
                body = self._create(client, payload)
            except ProviderError as e:
                if e.code == UNCERTAIN_CODE:  # custo registrado por precaução: o relatório nunca subestima o gasto
                    e.cost_cents = self.estimated_cost_cents(seconds)
                raise
            task_id = str(body["id"])
            if on_task:  # registrado antes da consulta: uma queda do worker não perde a tarefa já paga
                on_task(task_id)
            est = body.get("estimatedCost")
            est = float(est) if isinstance(est, (int, float)) else None
            return self._finish(client, task_id, out_path, seconds, est)

    def resume(self, *, task_id: str, duration_seconds: float, out_path: str) -> ProviderResult:
        """Retoma uma tarefa criada por um job anterior (queda do worker ou tempo limite) sem criar outra."""
        if not self.configured():
            raise ProviderNotConfigured("Animação (Runway) aguardando configuração: defina RUNWAY_API_KEY")
        with self._client() as client:
            return self._finish(client, task_id, out_path, duration(duration_seconds), None)
