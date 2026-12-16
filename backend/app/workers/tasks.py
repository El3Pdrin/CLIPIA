from app.services import jobs, maintenance
from app.workers.celery_app import celery_app


@celery_app.task(name="jobs.run", max_retries=0)
def run_job_task(job_id: str) -> None:
    # run_job é idempotente (claim condicional queued→running): reentregas não reexecutam nem cobram de novo.
    jobs.run_job(job_id)


@celery_app.task(name="jobs.reap")
def reap_task() -> int:
    return jobs.reap_stale_jobs()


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


@celery_app.task(name="payments.reconcile", soft_time_limit=900, time_limit=1200)
def payments_reconcile_task() -> dict:
    """Uma rodada por vez (trava no Redis com expiração): rodadas atrasadas ou reentregues não rodam em paralelo."""
    import time
    import uuid

    import redis

    from app.core.config import get_settings

    r = redis.Redis.from_url(get_settings().REDIS_URL, socket_connect_timeout=2, socket_timeout=5)
    token = uuid.uuid4().hex
    if not r.set(RECONCILE_LOCK, token, nx=True, ex=1200):
        return {"skipped": "outra rodada em andamento"}
    try:
        return maintenance.payments_reconcile_tick(deadline=time.monotonic() + RECONCILE_BUDGET_SECONDS)
    finally:
        if r.get(RECONCILE_LOCK) == token.encode():
            r.delete(RECONCILE_LOCK)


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
