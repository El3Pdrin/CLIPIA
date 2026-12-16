from celery import Celery

from app.core.config import get_settings

s = get_settings()
celery_app = Celery("app", broker=s.REDIS_URL, backend=s.REDIS_URL, include=["app.workers.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_always_eager=s.CELERY_TASK_ALWAYS_EAGER,
    task_default_queue="default",
    # Reconciliação financeira em fila própria (worker "billing"): nunca disputa os workers de geração de vídeo.
    task_routes={"jobs.run": {"queue": "default"}, "payments.reconcile": {"queue": "billing"}},
    beat_schedule={
        "reap-stale-jobs": {"task": "jobs.reap", "schedule": 900.0},
        "cleanup-chat-attachments": {"task": "chat.cleanup_attachments", "schedule": 3600.0},
        "expire-subscriptions": {"task": "subscriptions.expire", "schedule": 3600.0},
        "credit-lots-tick": {"task": "credits.lots_tick", "schedule": 3600.0},
        # expires: uma rodada que não começou em 25 min é descartada (a próxima já vem); nunca acumula na fila
        "payments-reconcile": {"task": "payments.reconcile", "schedule": 1800.0, "options": {"expires": 1500}},
        "youtube-sync-channels": {"task": "youtube.sync_channels", "schedule": 3600.0},
        "youtube-process-publications": {"task": "youtube.process_publications", "schedule": 60.0},
        "youtube-sync-analytics": {"task": "youtube.sync_analytics", "schedule": 3600.0},
        "youtube-batch-tick": {"task": "youtube.batch_tick", "schedule": 60.0},
    },
    timezone="UTC",
)
