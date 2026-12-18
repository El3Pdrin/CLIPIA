from app.services import jobs, maintenance
from app.workers.celery_app import celery_app


@celery_app.task(name="jobs.run", max_retries=0, soft_time_limit=jobs.JOB_SOFT_TIME_LIMIT, time_limit=jobs.JOB_TIME_LIMIT)
def run_job_task(job_id: str) -> None:
    # run_job é idempotente (claim condicional queued→running): reentregas não reexecutam nem cobram de novo.
    jobs.run_job(job_id)


@celery_app.task(name="jobs.reap")
def reap_task() -> int:
    return jobs.reap_stale_jobs()


@celery_app.task(name="maintenance.cleanup_storage")
def cleanup_storage_task() -> dict:
    return maintenance.cleanup_storage()


@celery_app.task(name="chat.cleanup_attachments")
def cleanup_attachments_task() -> int:
    return maintenance.cleanup_orphan_attachments()


@celery_app.task(name="subscriptions.expire")
def expire_subscriptions_task() -> int:
    return maintenance.expire_subscriptions()


@celery_app.task(name="credits.lots_tick")
def credit_lots_task() -> dict:
    return maintenance.credit_lots_tick()


RECONCILE_LOCK = "lock:payments.reconcile"
RECONCILE_BUDGET_SECONDS = 600  # a rodada para de pegar registros novos após 10 min (o restante fica para a próxima)


@celery_app.task(name="payments.reconcile", bind=True, soft_time_limit=900, time_limit=1200)
def payments_reconcile_task(self) -> dict:
    """Uma rodada por vez (trava no Redis com expiração): rodadas atrasadas ou reentregues não rodam em paralelo.
    Cada rodada que roda de fato é registrada em billing_runs (o registro nunca interrompe a reconciliação)."""
    import time
    import uuid

    import redis
    from celery.exceptions import SoftTimeLimitExceeded

    from app.core.config import get_settings
    from app.services import billing_monitor

    r = redis.Redis.from_url(get_settings().REDIS_URL, socket_connect_timeout=2, socket_timeout=5)
    token = uuid.uuid4().hex
    if not r.set(RECONCILE_LOCK, token, nx=True, ex=1200):
        return {"skipped": "outra rodada em andamento"}  # não é execução: não conta como sucesso nem falha
    run_id = str(getattr(self.request, "id", None) or token)[:64]
    started = time.monotonic()
    billing_monitor.run_started(run_id)
    try:
        out = maintenance.payments_reconcile_tick(deadline=time.monotonic() + RECONCILE_BUDGET_SECONDS)
    except SoftTimeLimitExceeded as e:
        billing_monitor.run_finished(run_id, started, error=e, interrupted=True)
        raise
    except BaseException as e:
        billing_monitor.run_finished(run_id, started, error=e, interrupted=not isinstance(e, Exception))
        raise
    finally:
        try:
            if r.get(RECONCILE_LOCK) == token.encode():
                r.delete(RECONCILE_LOCK)
        except redis.RedisError:
            pass  # a trava expira sozinha (ex=1200)
    billing_monitor.run_finished(run_id, started, out=out)
    return out


@celery_app.task(name="billing.heartbeat", ignore_result=True)
def billing_heartbeat_task() -> None:
    """Tique do monitoramento: agendado pelo beat e executado na fila billing (prova beat → fila → worker)."""
    from app.services import billing_monitor

    billing_monitor.tick()


@celery_app.task(name="youtube.sync_channels")
def youtube_sync_task() -> int:
    from app.services import youtube

    return youtube.sync_due_channels()


@celery_app.task(name="youtube.upload", max_retries=0)
def youtube_upload_task(publication_id: str) -> None:
    from app.services import youtube_publish

    youtube_publish.run_upload(publication_id)


@celery_app.task(name="youtube.process_publications")
def youtube_publications_task() -> int:
    from app.services import youtube_publish

    return youtube_publish.process_due()


@celery_app.task(name="youtube.sync_analytics")
def youtube_analytics_task() -> int:
    from app.services import youtube_analytics

    return youtube_analytics.sync_due()


@celery_app.task(name="youtube.batch_advance")
def youtube_batch_advance_task(batch_id: str) -> None:
    import uuid

    from app.core.db import SessionLocal
    from app.services import youtube_batch

    with SessionLocal() as db:
        youtube_batch.advance(db, uuid.UUID(batch_id))


@celery_app.task(name="youtube.batch_tick")
def youtube_batch_tick_task() -> int:
    from app.services import youtube_batch

    return youtube_batch.tick()
