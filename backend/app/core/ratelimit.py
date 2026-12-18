"""Rate limit de janela fixa (Redis; fallback em memória para dev/testes)."""
import threading
import time

from fastapi import HTTPException, Request

from app.core.config import get_settings

_mem: dict[str, tuple[int, float]] = {}
_lock = threading.Lock()
_redis = None
_redis_failed_at = 0.0
REDIS_RETRY_SECONDS = 30


def _client():
    global _redis, _redis_failed_at
    if _redis is None and get_settings().ENV != "test" and time.monotonic() - _redis_failed_at >= REDIS_RETRY_SECONDS:
        try:
            import redis

            r = redis.Redis.from_url(get_settings().REDIS_URL, socket_connect_timeout=0.5, socket_timeout=0.5)
            r.ping()
            _redis = r
        except Exception:
            _redis, _redis_failed_at = None, time.monotonic()
    return _redis


def hit(key: str, limit: int, window: int = 60) -> bool:
    r = _client()
    if r is not None:
        try:
            k = f"rl:{key}:{int(time.time() // window)}"
            n = r.incr(k)
            if n == 1:
                r.expire(k, window)
            return n <= limit
        except Exception:
            _drop_redis()
    now = time.time()
    with _lock:
        count, start = _mem.get(key, (0, now))
        if now - start >= window:
            count, start = 0, now
        count += 1
        _mem[key] = (count, start)
        return count <= limit


def _drop_redis() -> None:
    """Redis caiu no meio do uso: volta para a memória e tenta reconectar depois de REDIS_RETRY_SECONDS."""
    global _redis, _redis_failed_at
    _redis, _redis_failed_at = None, time.monotonic()


def reset() -> None:
    with _lock:
        _mem.clear()


def client_ip(request: Request) -> str:
    """IP do cliente. X-Forwarded-For só é considerado atrás de proxies confiáveis (TRUSTED_PROXY_HOPS):
    usa a entrada adicionada pelo proxy mais próximo, que o cliente não consegue forjar."""
    direct = request.client.host if request.client else "unknown"
    hops = get_settings().TRUSTED_PROXY_HOPS
    fwd = request.headers.get("x-forwarded-for")
    if hops <= 0 or not fwd:
        return direct
    chain = [p.strip() for p in fwd.split(",") if p.strip()]
    return chain[-hops] if len(chain) >= hops else (chain[0] if chain else direct)


def limiter(scope: str, auth: bool = False):
    def dep(request: Request):
        s = get_settings()
        if not s.RATE_LIMIT_ENABLED:
            return
        limit = s.RATE_LIMIT_AUTH_PER_MINUTE if auth else s.RATE_LIMIT_PER_MINUTE
        if not hit(f"{scope}:{client_ip(request)}", limit):
            raise HTTPException(429, "Muitas requisições. Aguarde um momento e tente novamente.")

    return dep
