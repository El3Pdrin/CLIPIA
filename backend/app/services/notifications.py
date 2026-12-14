"""Central de notificações.

- `notify` respeita preferências por categoria (financeiro e avisos administrativos não podem ser desativados).
- `dedupe_key` + unique no banco impedem duplicatas.
- Entrega em tempo real só após o COMMIT (nada é anunciado se a transação for desfeita).
"""
import uuid

from sqlalchemy import event, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Notification, NotificationPreference, User, utcnow

CATEGORIES = {
    "social": {"label": "Comunidade", "description": "Novos seguidores, curtidas, comentários e respostas", "locked": False,
               "kinds": ("follow", "like", "comment", "reply")},
    "chat": {"label": "Bate-papo", "description": "Respostas e menções nas salas", "locked": False,
             "kinds": ("chat_reply", "chat_mention")},
    "projects": {"label": "Projetos e publicações", "description": "Gerações concluídas, falhas, lotes e publicações (Comunidade e YouTube)", "locked": False,
                 "kinds": ("job_succeeded", "job_failed", "post_published", "youtube_channel", "youtube_batch", "youtube_publication")},
    "billing": {"label": "Créditos e pagamentos", "description": "Pagamentos, assinatura, ajustes e reembolsos", "locked": True,
                "kinds": ("payment_approved", "payment_rejected", "payment_refunded", "credits_adjusted", "refund",
                          "subscription_activated", "subscription_canceled", "subscription_past_due", "credits_low",
                          "subscription_upgraded", "subscription_upgrade_failed")},
    "admin": {"label": "Avisos da CLIPIA", "description": "Comunicados administrativos e decisões de moderação", "locked": True,
              "kinds": ("admin_notice", "moderation")},
}
KIND_CATEGORY = {k: c for c, meta in CATEGORIES.items() for k in meta["kinds"]}
_PENDING = "pending_notifications"


def category_of(kind: str) -> str:
    return KIND_CATEGORY.get(kind, "admin")


def get_prefs(db: Session, user_id) -> dict:
    row = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user_id))
    stored = row.prefs if row else {}
    return {c: (True if meta["locked"] else bool(stored.get(c, True))) for c, meta in CATEGORIES.items()}


def set_prefs(db: Session, user_id, values: dict) -> dict:
    row = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user_id))
    current = dict(row.prefs) if row else {}
    for c, v in values.items():
        if c in CATEGORIES and not CATEGORIES[c]["locked"]:
            current[c] = bool(v)
    if row:
        row.prefs = current
    else:
        try:
            with db.begin_nested():
                db.add(NotificationPreference(user_id=user_id, prefs=current))
                db.flush()
        except IntegrityError:
            row = db.scalar(select(NotificationPreference).where(NotificationPreference.user_id == user_id))
            row.prefs = current
    db.commit()
    return get_prefs(db, user_id)


def _enabled(db: Session, user_id, kind: str) -> bool:
    cat = category_of(kind)
    if CATEGORIES[cat]["locked"]:
        return True
    return get_prefs(db, user_id)[cat]


def notify(db: Session, user_id, kind: str, title: str, body: str = "", link: str | None = None,
           dedupe_key: str | None = None) -> None:
    if not _enabled(db, user_id, kind):
        return
    if dedupe_key is not None and db.scalar(
            select(Notification.id).where(Notification.user_id == user_id, Notification.dedupe_key == dedupe_key)):
        return
    n = Notification(user_id=user_id, kind=kind, title=title[:200], body=body, link=link, dedupe_key=dedupe_key)
    if dedupe_key is None:
        db.add(n)
        db.flush()
    else:
        try:
            with db.begin_nested():
                db.add(n)
                db.flush()
        except IntegrityError:
            return
    db.info.setdefault(_PENDING, []).append(n)


def broadcast(db: Session, title: str, body: str, link: str | None, actor_id) -> int:
    """Aviso administrativo para todos os usuários ativos (insert em lote, sem duplicar)."""
    key = f"admin_notice:{uuid.uuid4().hex}"
    ids = list(db.scalars(select(User.id).where(User.is_blocked.is_(False))))
    now = utcnow()
    for i in range(0, len(ids), 1000):
        db.execute(insert(Notification), [
            {"id": uuid.uuid4(), "user_id": uid, "kind": "admin_notice", "title": title[:200], "body": body, "link": link,
             "dedupe_key": key, "created_at": now} for uid in ids[i:i + 1000]])
    db.info["broadcast_notice"] = True
    return len(ids)


def serialize(n: Notification) -> dict:
    return {"id": str(n.id), "kind": n.kind, "category": category_of(n.kind), "title": n.title, "body": n.body,
            "link": n.link, "read_at": n.read_at.isoformat() if n.read_at else None, "created_at": n.created_at.isoformat()}


@event.listens_for(Session, "after_commit")
def _deliver(session: Session) -> None:
    pending = session.info.pop(_PENDING, None)
    broadcast_flag = session.info.pop("broadcast_notice", None)
    if not pending and not broadcast_flag:
        return
    from app.services.realtime import hub

    for n in pending or []:
        hub.publish({"type": "notification.created", "scope": "user", "user_id": str(n.user_id), "notification": serialize(n)})
    if broadcast_flag:
        hub.publish({"type": "notifications.refresh", "scope": "global"})


@event.listens_for(Session, "after_rollback")
def _discard(session: Session) -> None:
    session.info.pop(_PENDING, None)
    session.info.pop("broadcast_notice", None)
