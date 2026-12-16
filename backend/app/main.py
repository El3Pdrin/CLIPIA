import json
import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import (
    admin_routes,
    auth,
    chat_routes,
    community_routes,
    studio_routes,
    user_routes,
    youtube_analytics_routes,
    youtube_batch_routes,
    youtube_production_routes,
    youtube_publication_routes,
    youtube_routes,
)
from app.core.config import get_settings
from app.core.errors import DomainError, TechnicalError
from app.services.pricing import PricingError

settings = get_settings()


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {"ts": self.formatTime(record), "level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        for k in ("request_id", "method", "path", "status", "ms"):
            if hasattr(record, k):
                data[k] = getattr(record, k)
        if record.exc_info:
            data["exc"] = self.formatException(record.exc_info)
        return json.dumps(data, ensure_ascii=False)


_handler = logging.StreamHandler()
_handler.setFormatter(_JsonFormatter() if settings.LOG_JSON else
                      logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
logging.basicConfig(level=settings.LOG_LEVEL.upper(), handlers=[_handler], force=True)
log = logging.getLogger("api")

_errors = settings.production_errors() + settings.environment_errors()
if _errors:
    raise RuntimeError("Configuração de produção inválida: " + "; ".join(_errors))
for _w in settings.production_warnings():
    log.warning(_w)

app = FastAPI(
    title=f"{settings.BRAND_NAME} API",
    version="1.0.0",
    description="API da CLIPIA: Criar Clipes, Criar Vídeo 3D, Comunidade e Bate-papo.",
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "Idempotency-Key"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if not request.url.path.startswith(("/docs", "/openapi.json")):
        resp.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if settings.COOKIE_SECURE:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return resp


@app.middleware("http")
async def request_context(request: Request, call_next):
    """X-Request-ID (gerado ou propagado do proxy) + log de acesso com duração."""
    rid = request.headers.get("x-request-id", "")
    rid = rid if 8 <= len(rid) <= 64 and rid.replace("-", "").isalnum() else uuid.uuid4().hex
    request.state.request_id = rid
    start = time.perf_counter()
    try:
        resp = await call_next(request)
    except Exception:
        log.exception("Erro não tratado", extra={"request_id": rid, "method": request.method, "path": request.url.path})
        resp = JSONResponse({"detail": "Erro interno. Tente novamente em instantes.", "code": "internal", "request_id": rid},
                            status_code=500)
    resp.headers["X-Request-ID"] = rid
    if request.url.path not in ("/api/v1/health", "/api/v1/health/ready"):
        logging.getLogger("access").info(
            "%s %s %s", request.method, request.url.path, resp.status_code,
            extra={"request_id": rid, "method": request.method, "path": request.url.path, "status": resp.status_code,
                   "ms": round((time.perf_counter() - start) * 1000, 1)})
    return resp


@app.exception_handler(DomainError)
async def domain_error(_: Request, exc: DomainError):
    return JSONResponse({"detail": exc.message, "code": exc.code, **getattr(exc, "extra", {})}, status_code=exc.status_code)


@app.exception_handler(TechnicalError)
async def technical_error(request: Request, exc: TechnicalError):
    log.error("Falha técnica: %s", exc.message, extra={"request_id": getattr(request.state, "request_id", None)})
    return JSONResponse({"detail": "Falha temporária em um provedor. Tente novamente.", "code": exc.code}, status_code=502)


@app.exception_handler(PricingError)
async def pricing_error(_: Request, exc: PricingError):
    return JSONResponse({"detail": str(exc), "code": "pricing"}, status_code=400)


PREFIX = "/api/v1"
app.include_router(auth.router, prefix=PREFIX)
app.include_router(user_routes.router, prefix=PREFIX)
app.include_router(studio_routes.router, prefix=PREFIX)
app.include_router(admin_routes.router, prefix=PREFIX)
app.include_router(community_routes.router, prefix=PREFIX)
app.include_router(chat_routes.router, prefix=PREFIX)
app.include_router(youtube_routes.router, prefix=PREFIX)
app.include_router(youtube_production_routes.router, prefix=PREFIX)
app.include_router(youtube_publication_routes.router, prefix=PREFIX)
app.include_router(youtube_analytics_routes.router, prefix=PREFIX)
app.include_router(youtube_batch_routes.router, prefix=PREFIX)


@app.get(f"{PREFIX}/health/ready", tags=["system"])
def ready():
    """Readiness: banco acessível e migrations aplicadas (usado pelo orquestrador/load balancer)."""
    from app.core.db import engine

    checks = {}
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            checks["database"] = "ok"
    except Exception:
        log.exception("Readiness: banco indisponível")
        checks["database"] = "error"
    # Reconciliação financeira (worker billing): problema aqui DEGRADA, mas não tira a API do ar (continua 200).
    # Resposta pública: só códigos dos problemas; detalhes ficam no painel admin.
    from app.services import billing_monitor

    billing = {"status": "not_required", "problems": []}
    if billing_monitor.required():
        b = billing_monitor.check()
        billing = {"status": b["status"], "problems": b["problems"]}
    checks["billing"] = billing["status"]
    if checks["database"] != "ok":
        return JSONResponse({"status": "unavailable", "checks": checks, "billing": billing}, status_code=503)
    return JSONResponse({"status": "degraded" if billing["status"] == "degraded" else "ok", "checks": checks,
                         "billing": billing}, status_code=200)
