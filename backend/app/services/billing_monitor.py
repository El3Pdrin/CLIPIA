"""Monitoramento da reconciliação financeira (worker "billing").

- Execuções: uma linha em billing_runs por rodada (início, fim, duração, registros, erros, estado, motivo sem segredos).
- Heartbeats no Redis: processo do worker billing, processo do beat e um "tique" agendado pelo beat e executado
  na fila billing (prova o caminho beat → fila → worker, não só que os processos subiram).
- check(): estado consolidado para /health/ready e para o painel admin.
Nenhuma falha daqui interrompe a reconciliação: o registro é feito em sessão própria e os erros só vão para o log.
"""
import logging
import re
import socket
import sys
import threading
import time
from contextlib import nullcontext
from datetime import datetime, timedelta

from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import BillingRun, utcnow

log = logging.getLogger("billing_monitor")

TASK = "payments.reconcile"
QUEUE = "billing"
STALE_AFTER = timedelta(hours=2)          # sem rodada bem-sucedida há mais que isso: degradado
RUN_TIMEOUT = timedelta(seconds=1200)     # time_limit da task: rodada "running" além disso travou ou foi morta
WORKER_KEY = "monitor:worker:billing:"    # + hostname (TTL): processo do worker billing vivo
BEAT_KEY = "monitor:beat"                 # TTL: processo do beat vivo
TICK_KEY = "monitor:billing:tick"         # gravado pela task billing.heartbeat (agendada pelo beat, fila billing)
HEARTBEAT_EVERY = 30
HEARTBEAT_TTL = 120
TICK_EVERY = 300
TICK_STALE = timedelta(seconds=TICK_EVERY * 3)
QUEUE_BACKLOG_ALERT = 20

_SECRET = re.compile(r"(\$aact_[\w-]+|(?i:(?:access_token|token|api[_-]?key|secret|password|authorization)\s*[=:]\s*)\S+"
                     r"|[a-z]+://[^\s:/@]*:[^\s@]+@)")


def redact(text: str) -> str:
    """Motivo de falha seguro para gravar/exibir: sem chaves, tokens ou senhas em URLs."""
    return _SECRET.sub("***", text or "")[:300]


def _reason(e: BaseException) -> str:
    msg = getattr(e, "message", None) or str(e)
    return redact(f"{type(e).__name__}: {msg}" if msg else type(e).__name__)


def _redis():
    import redis

    return redis.Redis.from_url(get_settings().REDIS_URL, socket_connect_timeout=1, socket_timeout=2)


def _host() -> str:
    return socket.gethostname()[:120]


# ---------- registro das execuções (nunca levanta exceção)

def run_started(run_id: str) -> None:
    try:
        now = utcnow()
        with SessionLocal() as db:
            # rodadas que ficaram "running" além do limite: worker morto/reiniciado no meio — nunca contam como sucesso
            db.execute(update(BillingRun).where(BillingRun.status == "running", BillingRun.started_at < now - RUN_TIMEOUT,
                                                BillingRun.id != run_id)
                       .values(status="interrupted", finished_at=now,
                               reason="Execução não concluída (worker reiniciado, encerrado ou tempo limite)"))
            row = db.get(BillingRun, run_id)
            if row is None:
                db.add(BillingRun(id=run_id, task=TASK, status="running", started_at=now, processed=0, errors=0,
                                  worker=_host(), details={}))
            else:  # mesma task reentregue (acks_late): a mesma linha recomeça, sem duplicar
                row.status, row.started_at, row.finished_at, row.duration_ms = "running", now, None, None
                row.reason, row.worker = None, _host()
                row.details = {**(row.details or {}), "redelivered": int((row.details or {}).get("redelivered", 0)) + 1}
            db.commit()
    except Exception as e:  # noqa: BLE001 — monitoramento nunca derruba a reconciliação
        log.warning("Monitoramento: falha ao registrar início da reconciliação: %s", _reason(e))


def _counts(out: dict | None) -> tuple[int, int, bool]:
    processed = errors = 0
    stopped = False
    for part in (out or {}).values():
        if isinstance(part, dict):
            processed += int(part.get("checked") or 0)
            errors += int(part.get("errors") or 0)
            stopped = stopped or bool(part.get("stopped"))
    return processed, errors, stopped


def run_finished(run_id: str, started: float, out: dict | None = None, error: BaseException | None = None,
                 interrupted: bool = False) -> None:
    try:
        processed, errors, stopped = _counts(out)
        if interrupted:
            status, reason = "interrupted", "Interrompida: " + (_reason(error) if error else "tempo limite")
        elif error is not None:
            status, reason, errors = "failed", _reason(error), errors + 1
        elif failed := [k for k, v in (out or {}).items() if isinstance(v, dict) and v.get("failed")]:
            # P12: uma etapa inteira falhou (a outra rodou): nunca conta como sucesso nem como parcial
            status = "failed"
            reason = redact("Etapa com falha: " + "; ".join(f"{k}: {(out[k].get('error') or 'erro')}" for k in failed))
        elif errors:
            status, reason = "partial", f"{errors} registro(s) com erro; os demais foram processados (ver logs)"
        elif stopped:
            status, reason = "partial", "Tempo da rodada esgotado; o restante fica para a próxima"
        else:
            status, reason = "success", None
        with SessionLocal() as db:
            row = db.get(BillingRun, run_id)
            if row is None:  # início não registrado (falha anterior do monitoramento): registra só o fim
                row = BillingRun(id=run_id, task=TASK, started_at=utcnow(), worker=_host(), details={})
                db.add(row)
            row.status, row.reason, row.processed, row.errors = status, reason, processed, errors
            row.finished_at = utcnow()
            row.duration_ms = int((time.monotonic() - started) * 1000)
            row.details = {**(row.details or {}), "result": out if isinstance(out, dict) else None}
            db.commit()
    except Exception as e:  # noqa: BLE001
        log.warning("Monitoramento: falha ao registrar fim da reconciliação: %s", _reason(e))


# ---------- heartbeats (processos do worker billing e do beat)

_stop = threading.Event()


def consumes_billing(argv: list[str] | None = None) -> bool:
    """Este processo é um worker que consome a fila billing (-Q/--queues)?"""
    argv = list(sys.argv if argv is None else argv)
    for i, a in enumerate(argv):
        val = a.split("=", 1)[1] if a.startswith("--queues=") else a[2:] if a.startswith("-Q") and len(a) > 2 else \
            argv[i + 1] if a in ("-Q", "--queues") and i + 1 < len(argv) else None
        if val is not None and QUEUE in val.split(","):
            return True
    return False


def beat(key: str) -> bool:
    try:
        _redis().set(key, utcnow().isoformat(), ex=HEARTBEAT_TTL)
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("Monitoramento: heartbeat %s não gravado: %s", key, _reason(e))
        return False


def start_heartbeat(key: str) -> threading.Thread:
    _stop.clear()

    def loop():
        while not _stop.is_set():
            beat(key)
            _stop.wait(HEARTBEAT_EVERY)

    t = threading.Thread(target=loop, name=f"heartbeat:{key}", daemon=True)
    t.start()
    return t


def stop_heartbeat(key: str) -> None:
    _stop.set()
    try:
        _redis().delete(key)  # encerramento limpo: o health mostra "parado" na hora, sem esperar o TTL
    except Exception:  # noqa: BLE001
        pass


def worker_key() -> str:
    return WORKER_KEY + _host()


def tick() -> None:
    """Executado pela task billing.heartbeat (beat → fila billing → worker)."""
    try:
        _redis().set(TICK_KEY, utcnow().isoformat(), ex=int(TICK_STALE.total_seconds()) * 4)
    except Exception as e:  # noqa: BLE001
        log.warning("Monitoramento: tique da fila billing não gravado: %s", _reason(e))


# ---------- estado consolidado

def _age(raw, now: datetime) -> float | None:
    if not raw:
        return None
    try:
        ts = datetime.fromisoformat(raw.decode() if isinstance(raw, bytes) else str(raw))
    except ValueError:
        return None
    return max(0.0, (now - ts).total_seconds())


def _aware(dt: datetime | None) -> datetime | None:
    from datetime import UTC

    return dt.replace(tzinfo=UTC) if dt and dt.tzinfo is None else dt


def _run(r: BillingRun | None) -> dict | None:
    if r is None:
        return None
    return {"id": r.id, "status": r.status, "started_at": _aware(r.started_at).isoformat(),
            "finished_at": _aware(r.finished_at).isoformat() if r.finished_at else None, "duration_ms": r.duration_ms,
            "processed": r.processed, "errors": r.errors, "reason": r.reason, "worker": r.worker}


def required() -> bool:
    """Reconciliação só é exigida com um provedor de pagamento real configurado."""
    return get_settings().PAYMENT_PROVIDER != "mock"


def check(history: int = 0, db=None) -> dict:
    """Estado da reconciliação. Nunca levanta exceção: falha ao verificar = degradado ('monitor_error').
    db: sessão já aberta da requisição (somente leitura); sem ela, abre uma própria."""
    now = utcnow()
    problems: list[str] = []
    out: dict = {"required": required(), "redis": "unknown", "queue": {"name": QUEUE, "status": "unknown", "backlog": None},
                 "worker": {"status": "unknown", "hosts": []}, "beat": {"status": "unknown", "seconds_since_heartbeat": None},
                 "seconds_since_tick": None, "stale_after_seconds": int(STALE_AFTER.total_seconds())}
    # Redis, fila, worker e beat
    try:
        r = _redis()
        r.ping()
        out["redis"] = "ok"
        backlog = int(r.llen(QUEUE) or 0)
        hosts = sorted(k.decode().removeprefix(WORKER_KEY) if isinstance(k, bytes) else str(k).removeprefix(WORKER_KEY)
                       for k in r.scan_iter(match=WORKER_KEY + "*", count=100))
        beat_age, tick_age = _age(r.get(BEAT_KEY), now), _age(r.get(TICK_KEY), now)
        out["worker"] = {"status": "ok" if hosts else "down", "hosts": hosts}
        out["beat"] = {"status": "ok" if beat_age is not None and beat_age <= HEARTBEAT_TTL else "down",
                       "seconds_since_heartbeat": int(beat_age) if beat_age is not None else None}
        out["seconds_since_tick"] = int(tick_age) if tick_age is not None else None
        tick_ok = tick_age is not None and tick_age <= TICK_STALE.total_seconds()
        out["queue"] = {"name": QUEUE, "backlog": backlog,
                        "status": "backlog" if backlog > QUEUE_BACKLOG_ALERT else "ok" if tick_ok else "stalled"}
        if not hosts:
            problems.append("worker_down")
        if out["beat"]["status"] != "ok":
            problems.append("beat_down")
        if out["queue"]["status"] == "backlog":
            problems.append("queue_backlog")
        elif not tick_ok and hosts and out["beat"]["status"] == "ok":
            problems.append("queue_stalled")  # processos vivos, mas o tique agendado não passou pela fila
    except Exception as e:  # noqa: BLE001
        out["redis"] = "error"
        out["redis_error"] = _reason(e)
        problems.append("redis_unavailable")
    # execuções registradas
    try:
        with (nullcontext(db) if db is not None else SessionLocal()) as db:
            last = db.scalar(select(BillingRun).order_by(BillingRun.started_at.desc()).limit(1))
            ok = db.scalar(select(BillingRun).where(BillingRun.status == "success")
                           .order_by(BillingRun.finished_at.desc()).limit(1))
            stuck = db.scalar(select(BillingRun.id).where(BillingRun.status == "running",
                                                          BillingRun.started_at < now - RUN_TIMEOUT).limit(1))
            out["last_run"], out["last_success"] = _run(last), _run(ok)
            if history:
                out["runs"] = [_run(x) for x in db.scalars(select(BillingRun).order_by(BillingRun.started_at.desc())
                                                           .limit(history))]
        since = (now - _aware(ok.finished_at)).total_seconds() if ok and ok.finished_at else None
        out["seconds_since_success"] = int(since) if since is not None else None
        if since is None or since > STALE_AFTER.total_seconds():
            problems.append("reconcile_stale")
        if stuck:
            problems.append("run_stuck")
        if last is not None and last.status in ("failed", "interrupted"):
            problems.append("last_run_failed")
        elif last is not None and last.status == "partial":
            problems.append("last_run_partial")
    except Exception as e:  # noqa: BLE001
        out["monitor_error"] = _reason(e)
        problems.append("monitor_error")
    out["problems"] = problems
    out["status"] = "ok" if not problems else "degraded"
    return out
