"""Tarefas periódicas de manutenção (Celery beat). Idempotentes: podem rodar em paralelo ou ser repetidas."""
import logging
import shutil
import time
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy import or_, select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import (
    ChatMessageAttachment,
    CommunityPost,
    GenerationJob,
    Subscription,
    VideoAsset,
    VideoCharacter,
    VideoProject,
    YoutubePublication,
    utcnow,
)
from app.providers import registry

log = logging.getLogger("maintenance")
ORPHAN_ATTACHMENT_HOURS = 24
# Pasta de trabalho sem job ativo e sem uso há mais que isso é resto de um job interrompido (SIGKILL/limite rígido)
WORK_DIR_STALE_SECONDS = 2 * 3600


def _job_id_from_dir(name: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(name.removeprefix("yt-"))
    except ValueError:
        return None


def cleanup_work_dirs(stale_seconds: int = WORK_DIR_STALE_SECONDS) -> int:
    """Apaga pastas de trabalho de jobs que não estão mais em andamento (o `finally` não roda num SIGKILL)."""
    root = Path(get_settings().WORK_DIR)
    if not root.is_dir():
        return 0
    cutoff = time.time() - stale_seconds
    candidates = {}
    for d in root.iterdir():
        job_id = _job_id_from_dir(d.name) if d.is_dir() else None
        if job_id and d.stat().st_mtime < cutoff:
            candidates[job_id] = d
    if not candidates:
        return 0
    with SessionLocal() as db:
        active = set(db.scalars(select(GenerationJob.id).where(GenerationJob.id.in_(candidates),
                                                               GenerationJob.status.in_(("queued", "running")))))
    removed = 0
    for job_id, d in candidates.items():
        if job_id in active:
            continue
        shutil.rmtree(d, ignore_errors=True)
        removed += not d.exists()
    if removed:
        log.info("Pastas de trabalho órfãs removidas: %s", removed)
    return removed


def purge_deleted_projects(batch: int = 200) -> int:
    """Apaga do armazenamento os arquivos de projetos excluídos há mais de PROJECT_FILE_RETENTION_DAYS.
    Preserva arquivos ainda em uso: publicação na comunidade, publicação no YouTube, referência de personagem
    e a mesma chave usada por outro projeto (ex.: cortes criados a partir de um render)."""
    cutoff = utcnow() - timedelta(days=get_settings().PROJECT_FILE_RETENTION_DAYS)
    storage = registry.get_storage()
    removed = 0
    with SessionLocal() as db:
        assets = list(db.scalars(
            select(VideoAsset).join(VideoProject, VideoProject.id == VideoAsset.project_id)
            .where(VideoProject.deleted_at.is_not(None), VideoProject.deleted_at < cutoff).limit(batch)))
        if not assets:
            return 0
        ids = [a.id for a in assets]
        in_use = set(db.scalars(select(CommunityPost.asset_id).where(CommunityPost.asset_id.in_(ids))))
        in_use |= set(db.scalars(select(CommunityPost.thumbnail_asset_id).where(CommunityPost.thumbnail_asset_id.in_(ids))))
        in_use |= set(db.scalars(select(YoutubePublication.video_asset_id).where(YoutubePublication.video_asset_id.in_(ids))))
        in_use |= set(db.scalars(select(YoutubePublication.thumbnail_asset_id).where(YoutubePublication.thumbnail_asset_id.in_(ids))))
        in_use |= set(db.scalars(select(VideoCharacter.reference_asset_id).where(VideoCharacter.reference_asset_id.in_(ids))))
        keys = {a.storage_key for a in assets}
        shared = set(db.scalars(
            select(VideoAsset.storage_key).outerjoin(VideoProject, VideoProject.id == VideoAsset.project_id)
            .where(VideoAsset.storage_key.in_(keys), VideoAsset.id.not_in(ids),
                   or_(VideoAsset.project_id.is_(None), VideoProject.deleted_at.is_(None),
                       VideoProject.deleted_at >= cutoff))))
        for a in assets:
            if a.id in in_use:
                continue
            if a.storage_key not in shared:
                try:
                    storage.delete(a.storage_key)
                except Exception:
                    log.exception("Falha ao apagar arquivo %s; nova tentativa no próximo ciclo", a.id)
                    continue
            db.delete(a)
            removed += 1
        db.commit()
    if removed:
        log.info("Arquivos de projetos excluídos removidos: %s", removed)
    return removed


def cleanup_storage() -> dict:
    from app.services import animation

    return {"work_dirs": cleanup_work_dirs(), "deleted_projects": purge_deleted_projects(),
            "animation_cache_projects": animation.purge()}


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

    out: dict = {}
    with SessionLocal() as db:
        # P12: uma etapa que falha por inteiro não impede a outra; a rodada é registrada como falha (billing_monitor)
        for name, run in (("payments", payments.reconcile), ("subscriptions", subscriptions.reconcile)):
            try:
                out[name] = run(db, deadline=deadline)
            except Exception as e:  # noqa: BLE001
                db.rollback()
                from celery.exceptions import SoftTimeLimitExceeded

                if isinstance(e, SoftTimeLimitExceeded):
                    raise
                log.error("Reconciliação (%s) falhou: %s", name, payments.safe_error(e))
                out[name] = {"checked": 0, "errors": 1, "failed": True, "error": payments.safe_error(e)}
    if any(v for k, v in out["payments"].items() if k in ("recovered", "updated")) or out["subscriptions"].get("charges_applied"):
        log.info("Reconciliação de pagamentos: %s", out)
    return out

