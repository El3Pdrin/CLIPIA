"""Tarefas periódicas de manutenção (Celery beat). Idempotentes: podem rodar em paralelo ou ser repetidas."""
import logging
from datetime import timedelta

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import ChatMessageAttachment, Subscription, utcnow
from app.providers import registry

log = logging.getLogger("maintenance")
ORPHAN_ATTACHMENT_HOURS = 24


def cleanup_orphan_attachments(max_age_hours: int = ORPHAN_ATTACHMENT_HOURS, batch: int = 500) -> int:
    """Remove uploads do bate-papo nunca anexados a uma mensagem (arquivo + registro)."""
    cutoff = utcnow() - timedelta(hours=max_age_hours)
    storage = registry.get_storage()
    removed = 0
    with SessionLocal() as db:
        rows = list(db.scalars(select(ChatMessageAttachment).where(ChatMessageAttachment.message_id.is_(None),
                                                                   ChatMessageAttachment.created_at < cutoff).limit(batch)))
        for a in rows:
            try:
                storage.delete(a.storage_key)
            except Exception:
                log.exception("Falha ao apagar anexo órfão %s; nova tentativa no próximo ciclo", a.id)
                continue
            db.delete(a)
            removed += 1
        db.commit()
    if removed:
        log.info("Anexos órfãos removidos: %s", removed)
    return removed


def expire_subscriptions() -> int:
    """Encerra assinaturas com cancelamento agendado cujo período pago terminou."""
    from app.services.subscriptions import _expire

    n = 0
    with SessionLocal() as db:
        subs = list(db.scalars(select(Subscription).where(Subscription.status == "active",
                                                          Subscription.cancel_at_period_end.is_(True),
                                                          Subscription.current_period_end <= utcnow()).with_for_update()))
        for sub in subs:
            _expire(sub, db)
            n += sub.status == "canceled"
        db.commit()
    return n


def credit_lots_tick() -> dict:
    """Libera ciclos mensais de planos anuais já pagos e aplica validades vencidas de lotes de créditos."""
    from app.services import credits, subscriptions

    with SessionLocal() as db:
        granted = subscriptions.grant_due(db)
        expired = credits.expire_lots(db)
        db.commit()
        synced = subscriptions.sync_pending_changes(db)
        overdue = subscriptions.notify_overdue(db)
        db.commit()
    return {"granted": granted, "expired": expired, "synced": synced, "overdue": overdue}


def payments_reconcile_tick(deadline: float | None = None) -> dict:
    """Consulta o gateway para pagamentos/assinaturas cujo webhook ou resposta de criação se perdeu (nunca cria cobrança)."""
    from app.services import payments, subscriptions

    with SessionLocal() as db:
        out = {"payments": payments.reconcile(db, deadline=deadline),
               "subscriptions": subscriptions.reconcile(db, deadline=deadline)}
    if any(v for k, v in out["payments"].items() if k in ("recovered", "updated")) or out["subscriptions"].get("charges_applied"):
        log.info("Reconciliação de pagamentos: %s", out)
    return out

