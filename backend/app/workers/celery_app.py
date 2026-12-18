from celery import Celery
from celery.signals import beat_init, worker_ready, worker_shutdown

from app.core.config import get_settings

s = get_settings()

MAINTENANCE_TASKS = (
    "jobs.reap", "chat.cleanup_attachments", "maintenance.cleanup_storage", "subscriptions.expire", "credits.lots_tick",
    "youtube.sync_channels", "youtube.upload", "youtube.process_publications", "youtube.sync_analytics",
    "youtube.batch_advance", "youtube.batch_tick",
)
# Maior que o limite rígido dos jobs (6 h) com folga: evita que o Redis reentregue um job ainda em execução.
VISIBILITY_TIMEOUT = 7 * 3600

celery_app = Celery("app", broker=s.REDIS_URL, backend=s.REDIS_URL, include=["app.workers.tasks"])
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_always_eager=s.CELERY_TASK_ALWAYS_EAGER,
    task_default_queue="default",
    # Reconciliação financeira em fila própria (worker "billing"): nunca disputa os workers de geração de vídeo.
    # Filas: "default" = gerações (renders longos); "billing" = reconciliação financeira;
    # "maintenance" = rotinas e publicações agendadas, que não podem esperar horas atrás de renders.
    task_routes={
        "jobs.run": {"queue": "default"},
        "payments.reconcile": {"queue": "billing"},
        "billing.heartbeat": {"queue": "billing"},
        **{name: {"queue": "maintenance"} for name in MAINTENANCE_TASKS},
    },
    # Jobs podem durar até 6 h: a mensagem não pode voltar à fila (redelivery) antes do limite rígido.
    broker_transport_options={"visibility_timeout": VISIBILITY_TIMEOUT},
    # Recicla o processo filho de tempos em tempos (vazamentos de memória em renders longos).
    worker_max_tasks_per_child=50,
    # expires: uma rodada que não começou a tempo é descartada (a próxima já vem); nunca acumula na fila.
    beat_schedule={
        "reap-stale-jobs": {"task": "jobs.reap", "schedule": 900.0, "options": {"expires": 840}},
        "cleanup-chat-attachments": {"task": "chat.cleanup_attachments", "schedule": 3600.0, "options": {"expires": 3300}},
        "cleanup-storage": {"task": "maintenance.cleanup_storage", "schedule": 3600.0, "options": {"expires": 3300}},
        "expire-subscriptions": {"task": "subscriptions.expire", "schedule": 3600.0, "options": {"expires": 3300}},
        "credit-lots-tick": {"task": "credits.lots_tick", "schedule": 3600.0, "options": {"expires": 3300}},
        "payments-reconcile": {"task": "payments.reconcile", "schedule": 1800.0, "options": {"expires": 1500}},
        # monitoramento: tique a cada 5 min pela fila billing (descartado se não começar em 4 min)
        "billing-heartbeat": {"task": "billing.heartbeat", "schedule": 300.0, "options": {"expires": 240}},
        "youtube-sync-channels": {"task": "youtube.sync_channels", "schedule": 3600.0, "options": {"expires": 3300}},
        "youtube-process-publications": {"task": "youtube.process_publications", "schedule": 60.0, "options": {"expires": 55}},
        "youtube-sync-analytics": {"task": "youtube.sync_analytics", "schedule": 3600.0, "options": {"expires": 3300}},
        "youtube-batch-tick": {"task": "youtube.batch_tick", "schedule": 60.0, "options": {"expires": 55}},
    },
    timezone="UTC",
)


# ---------- monitoramento (heartbeats no Redis; falhas só vão para o log)
@worker_ready.connect
def _billing_worker_ready(sender=None, **_):
    from app.services import billing_monitor

    if billing_monitor.consumes_billing():
        billing_monitor.start_heartbeat(billing_monitor.worker_key())


@worker_shutdown.connect
def _billing_worker_shutdown(sender=None, **_):
    from app.services import billing_monitor

    if billing_monitor.consumes_billing():
        billing_monitor.stop_heartbeat(billing_monitor.worker_key())


@beat_init.connect
def _beat_ready(sender=None, **_):
    from app.services import billing_monitor

    billing_monitor.start_heartbeat(billing_monitor.BEAT_KEY)
