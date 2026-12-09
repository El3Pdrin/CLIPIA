"""Estúdio YouTube — Produções em Lote.

- Cada item é uma produção automática independente (projeto + job próprio, com reserva, captura e estorno
  de créditos pelo fluxo padrão da carteira única). Os itens rodam um de cada vez, na ordem da fila.
- Uma falha em um item nunca interrompe os demais.
- O lote só inicia com saldo para todos os itens pendentes, salvo se o usuário escolher explicitamente a execução
  parcial (processa enquanto houver saldo).
"""
import re
import uuid

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy import update as sql_update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, DomainError, InsufficientCredits, NotFound, UserInputError
from app.models import (
    GenerationJob,
    VideoProject,
    YoutubeBatchItem,
    YoutubeBatchJob,
    YoutubeChannel,
    YoutubeIdea,
    utcnow,
)
from app.services import credits, notifications
from app.services import youtube_production as prod
from app.services import youtube_styles as styles
from app.services import youtube_templates as tpl

MAX_ITEMS = 50
EDITABLE_CONFIG = ("draft", "paused")
RETRYABLE = ("failed", "insufficient_balance", "cancelled")
REMOVABLE = ("pending", "failed", "insufficient_balance", "cancelled")


class BatchConfig(BaseModel):
    template_id: uuid.UUID | None = None
    style_key: str | None = Field(None, max_length=60)
    duration_seconds: int = Field(480, ge=30, le=1800)
    language: str = Field("pt-BR", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    voice: str = Field("", max_length=80)
    speech_rate: float = Field(1.0, ge=0.5, le=2.0)
    aspect: str | None = None
    tone: str | None = Field(None, max_length=40)
    extra: str = Field("", max_length=2000)


class BatchIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    channel_id: uuid.UUID | None = None
    config: BatchConfig = Field(default_factory=BatchConfig)
    themes: list[str] = Field(default_factory=list, max_length=MAX_ITEMS)
    idea_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_ITEMS)
    import_text: str = Field("", max_length=20000)


class BatchPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    channel_id: uuid.UUID | None = None
    config: BatchConfig | None = None


class ItemsIn(BaseModel):
    themes: list[str] = Field(default_factory=list, max_length=MAX_ITEMS)
    idea_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_ITEMS)
    import_text: str = Field("", max_length=20000)


# ---------- validação ----------
def parse_list(text: str) -> list[str]:
    """Uma ideia por linha; remove numeração ("1.", "2)"), marcadores ("-", "*", "•") e linhas vazias."""
    out = []
    for line in (text or "").splitlines():
        t = re.sub(r"^\s*(?:\d+\s*[.)\-:]|[-*•])\s*", "", line).strip()
        if len(t) >= 3:
            out.append(t[:500])
    return out


def _check_config(db: Session, user, cfg: BatchConfig, channel_id) -> None:
    if channel_id:
        ch = db.get(YoutubeChannel, channel_id)
        if ch is None or ch.user_id != user.id or ch.status == "disconnected":
            raise NotFound("Canal não encontrado")
    if cfg.template_id:
        tpl.get_owned(db, user.id, cfg.template_id)
    if cfg.style_key:
        styles.resolve(db, user.id, cfg.style_key)
    if cfg.aspect and cfg.aspect not in prod.ASPECTS:
        raise UserInputError("Formato inválido.", code="bad_aspect")


def get_owned(db: Session, user_id, batch_id: uuid.UUID) -> YoutubeBatchJob:
    b = db.get(YoutubeBatchJob, batch_id)
    if b is None or b.user_id != user_id:
        raise NotFound("Lote não encontrado")
    return b


def items_of(db: Session, batch: YoutubeBatchJob) -> list[YoutubeBatchItem]:
    return list(db.scalars(select(YoutubeBatchItem).where(YoutubeBatchItem.batch_id == batch.id)
                           .order_by(YoutubeBatchItem.position, YoutubeBatchItem.created_at)))


def _add_items(db: Session, user, batch: YoutubeBatchJob, themes: list[str], idea_ids: list[uuid.UUID], import_text: str) -> int:
    entries: list[tuple[str, uuid.UUID | None]] = [(t.strip()[:500], None) for t in themes if len(t.strip()) >= 3]
    entries += [(t, None) for t in parse_list(import_text)]
    for iid in idea_ids:
        idea = db.get(YoutubeIdea, iid)
        if idea is None or idea.user_id != user.id or idea.deleted_at is not None:
            raise NotFound("Ideia não encontrada")
        entries.append(((idea.topic or idea.title)[:500], idea.id))
    existing = items_of(db, batch)
    if not entries:
        raise UserInputError("Adicione pelo menos uma ideia (mínimo de 3 caracteres).", code="sem_itens")
    if len(existing) + len(entries) > MAX_ITEMS:
        raise UserInputError(f"Um lote pode ter até {MAX_ITEMS} vídeos.", code="limite")
    pos = max((i.position for i in existing), default=-1) + 1
    for theme, iid in entries:
        db.add(YoutubeBatchItem(batch_id=batch.id, user_id=user.id, position=pos, theme=theme, idea_id=iid))
        pos += 1
    db.flush()
    return len(entries)


def create(db: Session, user, data: BatchIn) -> YoutubeBatchJob:
    _check_config(db, user, data.config, data.channel_id)
    b = YoutubeBatchJob(user_id=user.id, name=data.name.strip(), channel_id=data.channel_id,
                        config=data.config.model_dump(mode="json"), status="draft")
    db.add(b)
    db.flush()
    _add_items(db, user, b, data.themes, data.idea_ids, data.import_text)
    return b


def update(db: Session, user, b: YoutubeBatchJob, data: BatchPatch) -> YoutubeBatchJob:
    if data.name is not None:
        b.name = data.name.strip()
    if ("config" in data.model_fields_set and data.config is not None) or "channel_id" in data.model_fields_set:
        if b.status not in EDITABLE_CONFIG:
            raise Conflict("Pause o lote para alterar as configurações.")
        cfg = data.config or BatchConfig(**b.config)
        ch = data.channel_id if "channel_id" in data.model_fields_set else b.channel_id
        _check_config(db, user, cfg, ch)
        b.config, b.channel_id = cfg.model_dump(mode="json"), ch
    return b


def add_items(db: Session, user, b: YoutubeBatchJob, data: ItemsIn) -> int:
    if b.status in ("completed", "cancelled"):
        b.status = "paused"  # reabre o lote para os novos itens
    return _add_items(db, user, b, data.themes, data.idea_ids, data.import_text)


def remove_item(db: Session, b: YoutubeBatchJob, item_id: uuid.UUID) -> None:
    it = _item(db, b, item_id)
    if it.status not in REMOVABLE:
        raise Conflict("Este vídeo já está em produção ou concluído.")
    db.delete(it)


def reorder(db: Session, b: YoutubeBatchJob, ids: list[uuid.UUID]) -> None:
    items = items_of(db, b)
    if sorted(map(str, ids)) != sorted(str(i.id) for i in items):
        raise UserInputError("A nova ordem deve conter todos os vídeos do lote.", code="ordem")
    by_id = {i.id: i for i in items}
    for pos, iid in enumerate(ids):
        by_id[iid].position = pos


def _item(db: Session, b: YoutubeBatchJob, item_id: uuid.UUID) -> YoutubeBatchItem:
    it = db.get(YoutubeBatchItem, item_id)
    if it is None or it.batch_id != b.id:
        raise NotFound("Vídeo do lote não encontrado")
    return it


# ---------- custo ----------
def item_cost(b: YoutubeBatchJob) -> int:
    return prod.estimate_seconds(int(b.config.get("duration_seconds", 480)))[0]


def quote(db: Session, user, b: YoutubeBatchJob) -> dict:
    cost, breakdown = prod.estimate_seconds(int(b.config.get("duration_seconds", 480)))
    pending = sum(1 for i in items_of(db, b) if i.status == "pending")
    balance = credits.get_wallet(db, user.id).balance
    return {"per_video": cost, "breakdown": breakdown, "pending": pending, "total": cost * pending, "balance": balance,
            "sufficient": balance >= cost * pending, "affordable": min(pending, balance // cost) if cost else pending}


# ---------- controle ----------
def start(db: Session, user, b: YoutubeBatchJob, strategy: str) -> YoutubeBatchJob:
    if strategy not in ("all", "partial"):
        raise UserInputError("Estratégia inválida.", code="estrategia")
    if b.status not in ("draft", "paused"):
        raise Conflict("Este lote não pode ser iniciado agora.")
    q = quote(db, user, b)
    if not q["pending"]:
        raise UserInputError("Não há vídeos pendentes neste lote.", code="sem_pendentes")
    if strategy == "all" and not q["sufficient"]:
        raise InsufficientCredits(f"Saldo insuficiente para o lote: são necessários {q['total']} créditos e você tem {q['balance']}. "
                                  "Compre créditos ou escolha a execução parcial.")
    if strategy == "partial" and q["affordable"] < 1:
        raise InsufficientCredits(f"Saldo insuficiente: cada vídeo precisa de {q['per_video']} créditos.")
    b.status, b.strategy, b.finished_at = "running", strategy, None
    b.started_at = b.started_at or utcnow()
    return b


def pause(b: YoutubeBatchJob) -> YoutubeBatchJob:
    if b.status != "running":
        raise Conflict("Somente lotes em andamento podem ser pausados.")
    b.status = "paused"
    return b


def cancel(db: Session, b: YoutubeBatchJob) -> YoutubeBatchJob:
    if b.status in ("completed", "cancelled"):
        raise Conflict("Este lote já foi encerrado.")
    for it in items_of(db, b):
        if it.status == "pending":
            it.status, it.error_message = "cancelled", "Cancelado antes de iniciar."
    b.status = "cancelled"
    if not any(i.status == "running" for i in items_of(db, b)):
        b.finished_at = utcnow()
    return b


def retry(db: Session, b: YoutubeBatchJob, item_id: uuid.UUID | None) -> int:
    """Volta itens com falha (ou sem saldo/cancelados) para a fila. Cada nova tentativa cria uma produção nova."""
    targets = [_item(db, b, item_id)] if item_id else [i for i in items_of(db, b) if i.status in ("failed", "insufficient_balance")]
    n = 0
    for it in targets:
        if it.status not in RETRYABLE:
            raise Conflict("Somente vídeos com falha, sem saldo ou cancelados podem ser reprocessados.")
        if it.project_id:
            p = db.get(VideoProject, it.project_id)
            if p is not None and p.status != "completed" and p.deleted_at is None:
                p.deleted_at = utcnow()  # produção incompleta da tentativa anterior sai de Meus Projetos
        it.status, it.error_message, it.project_id, it.job_id = "pending", None, None, None
        n += 1
    if n and b.status in ("completed", "cancelled", "draft"):
        b.status = "paused" if b.status != "draft" else "draft"
        b.finished_at = None
    return n


def delete(db: Session, b: YoutubeBatchJob) -> None:
    if any(i.status == "running" for i in items_of(db, b)):
        raise Conflict("Aguarde o vídeo em produção terminar ou cancele o lote antes de excluí-lo.")
    db.delete(b)  # as produções já criadas continuam em Meus Projetos


# ---------- execução ----------
def _item_key(it: YoutubeBatchItem) -> str:
    return f"ytbatch:{it.id}:{it.attempts}"


def _sync_item(db: Session, it: YoutubeBatchItem) -> None:
    if it.status != "running":
        return
    if not it.job_id:  # job criado (commit) mas o vínculo não chegou a ser gravado: recupera pela chave determinística
        job = db.scalar(select(GenerationJob).where(GenerationJob.user_id == db.get(YoutubeBatchJob, it.batch_id).user_id,
                                                    GenerationJob.idempotency_key == _item_key(it)))
        if job is None:
            it.status = "pending"
            return
        it.job_id, it.project_id = job.id, job.project_id
    job = db.get(GenerationJob, it.job_id)
    if job is None:
        it.status, it.error_message = "failed", "A tarefa de produção não foi encontrada."
    elif job.status == "succeeded":
        it.status, it.error_message = "completed", None
    elif job.status in ("failed", "cancelled"):
        refunded = job.refund_status == "refunded"
        it.status = "failed"
        it.error_message = (job.error_message or "A produção falhou.") + (" Os créditos reservados foram devolvidos." if refunded else "")


def _finish_if_done(db: Session, b: YoutubeBatchJob) -> None:
    items = items_of(db, b)
    if any(i.status in ("running",) for i in items):
        return
    if b.status == "running" and not any(i.status == "pending" for i in items):
        b.status, b.finished_at = "completed", utcnow()
        done = sum(1 for i in items if i.status == "completed")
        bad = len(items) - done
        notifications.notify(db, b.user_id, "youtube_batch", f"Lote \"{b.name}\" concluído",
                             f"{done} vídeo(s) produzido(s)" + (f", {bad} com falha ou sem saldo." if bad else "."),
                             link=f"/app/youtube/lote/{b.id}", dedupe_key=f"yt_batch_done:{b.id}:{b.finished_at.isoformat()}")
    elif b.status == "cancelled" and not b.finished_at:
        b.finished_at = utcnow()


def _start_item(db: Session, b: YoutubeBatchJob, it: YoutubeBatchItem):
    from app.models import User

    user = db.get(User, b.user_id)
    cfg = BatchConfig(**b.config)
    # Chamado com o lote travado (FOR UPDATE): o item passa a "running" na MESMA transação que cria o job e a
    # reserva (create_job faz o commit), então outro advance concorrente nunca inicia o mesmo item duas vezes.
    item_id, batch_id = it.id, b.id
    db.flush()
    claimed = db.execute(sql_update(YoutubeBatchItem).where(YoutubeBatchItem.id == item_id, YoutubeBatchItem.status == "pending")
                         .values(status="running", attempts=YoutubeBatchItem.attempts + 1, job_id=None, error_message=None)
                         .execution_options(synchronize_session=False)).rowcount
    if not claimed:
        db.rollback()
        return None
    db.refresh(it)
    try:
        data = prod.ProductionIn(mode="automatic", theme=it.theme, idea_id=it.idea_id, channel_id=b.channel_id,
                                 template_id=cfg.template_id, style_key=cfg.style_key, duration_seconds=cfg.duration_seconds,
                                 language=cfg.language, voice=cfg.voice, speech_rate=cfg.speech_rate, aspect=cfg.aspect,
                                 tone=cfg.tone, extra=cfg.extra)
        project = prod.create(db, user, data)
        project.settings = {**project.settings, "batch_id": str(batch_id)}
        db.flush()
        job, _ = prod.start_auto(db, user, project, key=_item_key(it),
                                 extra_params={"batch_item_id": str(item_id), "batch_id": str(batch_id)})
    except InsufficientCredits:
        db.rollback()
        b, it = db.get(YoutubeBatchJob, batch_id), db.get(YoutubeBatchItem, item_id)
        msg = "Saldo insuficiente quando chegou a vez deste vídeo. Compre créditos e reprocesse."
        for other in items_of(db, b):  # os próximos também não teriam saldo: nada é cobrado
            if other.status == "pending" or other.id == item_id:
                other.status, other.error_message = "insufficient_balance", msg
        db.commit()
        return None
    except DomainError as e:  # validação, provedor indisponível etc.: só este item falha
        db.rollback()
        it = db.get(YoutubeBatchItem, item_id)
        it.status, it.error_message = "failed", e.message
        db.commit()
        return None
    it = db.get(YoutubeBatchItem, item_id)
    it.project_id, it.job_id, it.status, it.error_message = project.id, job.id, "running", None
    db.commit()
    return job


def advance(db: Session, batch_id) -> None:
    """Inicia o próximo item pendente quando não houver nenhum em produção. Seguro para chamadas repetidas."""
    from app.services.jobs import enqueue

    for _ in range(MAX_ITEMS + 1):
        b = db.scalar(select(YoutubeBatchJob).where(YoutubeBatchJob.id == batch_id).with_for_update())
        if b is None:
            return
        items = items_of(db, b)
        for it in items:
            _sync_item(db, it)
        _finish_if_done(db, b)
        if b.status != "running" or any(i.status == "running" for i in items):
            db.commit()
            return
        nxt = next((i for i in items if i.status == "pending"), None)
        if nxt is None:
            db.commit()
            return
        job = _start_item(db, b, nxt)  # mantém o lock do lote até o commit que cria o job
        if job is not None:
            enqueue(job.id)  # em modo eager executa aqui mesmo; no Celery, o próximo item sai quando este terminar
            db.expire_all()


def on_job_finished(job_id) -> None:
    from app.core.db import SessionLocal

    with SessionLocal() as db:
        job = db.get(GenerationJob, uuid.UUID(str(job_id)))
        if job is None or not (job.params or {}).get("batch_item_id") or job.status not in ("succeeded", "failed", "cancelled"):
            return
        it = db.get(YoutubeBatchItem, uuid.UUID(job.params["batch_item_id"]))
        if it is None:
            return
        _sync_item(db, it)
        db.commit()
        batch_id = it.batch_id
    if not get_settings().CELERY_TASK_ALWAYS_EAGER:
        from app.workers.tasks import youtube_batch_advance_task

        youtube_batch_advance_task.delay(str(batch_id))


def tick() -> int:
    """Tarefa periódica: retoma lotes em andamento (ex.: após reinício do worker)."""
    from app.core.db import SessionLocal

    with SessionLocal() as db:
        ids = list(db.scalars(select(YoutubeBatchJob.id).where(YoutubeBatchJob.status.in_(("running", "cancelled")),
                                                               YoutubeBatchJob.finished_at.is_(None)).limit(100)))
    for bid in ids:
        with SessionLocal() as db:
            advance(db, bid)
    return len(ids)


# ---------- serialização ----------
def serialize(db: Session, user, b: YoutubeBatchJob, *, detail: bool = True) -> dict:
    items = items_of(db, b)
    counts = {s: 0 for s in ("pending", "running", "completed", "failed", "cancelled", "insufficient_balance")}
    out_items, running_progress = [], 0
    for it in items:
        counts[it.status] = counts.get(it.status, 0) + 1
        job = db.get(GenerationJob, it.job_id) if it.job_id else None
        progress = 100 if it.status == "completed" else (job.progress if job and it.status == "running" else 0)
        if it.status == "running":
            running_progress += progress
        if detail:
            p = db.get(VideoProject, it.project_id) if it.project_id else None
            out_items.append({"id": str(it.id), "position": it.position, "theme": it.theme, "idea_id": str(it.idea_id) if it.idea_id else None,
                              "status": it.status, "progress": progress, "stage": job.stage if job and it.status == "running" else None,
                              "attempts": it.attempts, "error_message": it.error_message,
                              "project": {"id": str(p.id), "title": p.title, "status": p.status,
                                          "thumbnail_url": prod._url(db, (p.settings or {}).get("thumbnail_asset_id"))}
                              if p and p.deleted_at is None else None})
    active = len(items) - counts["cancelled"]
    overall = round((counts["completed"] * 100 + running_progress + (counts["failed"] + counts["insufficient_balance"]) * 100) / active) if active else 0
    cfg = b.config or {}
    t = None
    if cfg.get("template_id"):
        try:
            t = tpl.get_owned(db, user.id, uuid.UUID(cfg["template_id"]))
        except DomainError:
            t = None
    ch = db.get(YoutubeChannel, b.channel_id) if b.channel_id else None
    style = None
    if cfg.get("style_key"):
        try:
            style = styles.resolve(db, user.id, cfg["style_key"])["label"]
        except DomainError:
            style = None
    out = {"id": str(b.id), "name": b.name, "status": b.status, "strategy": b.strategy, "config": cfg,
           "labels": {"template": t.name if t else None, "style": style, "channel": ch.title if ch else None},
           "channel_id": str(b.channel_id) if b.channel_id else None, "counts": counts, "total": len(items),
           "overall_progress": min(100, overall),
           "started_at": b.started_at.isoformat() if b.started_at else None,
           "finished_at": b.finished_at.isoformat() if b.finished_at else None,
           "created_at": b.created_at.isoformat() if b.created_at else None}
    if detail:
        out["items"] = out_items
        out["quote"] = quote(db, user, b)
    return out
