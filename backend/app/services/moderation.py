"""Fila única de moderação: denúncias de publicações, comentários e mensagens do bate-papo.

Denúncias são agrupadas por conteúdo. Resolver aplica a decisão a TODAS as denúncias abertas daquele conteúdo,
registra auditoria e avisa o autor quando o conteúdo é removido (o denunciante nunca é identificado ao autor).
"""
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import (
    ChatMessage,
    ChatReport,
    ChatRoom,
    CommunityComment,
    CommunityPost,
    CommunityReport,
    User,
    UserProfile,
    utcnow,
)
from app.services import chat as chat_svc
from app.services import community as community_svc
from app.services.audit import audit
from app.services.notifications import notify

TARGETS = ("post", "comment", "message")


def _iso(dt):
    return dt.isoformat() if dt else None


def summary(db: Session) -> dict:
    by_type = dict(db.execute(select(CommunityReport.target_type, func.count(func.distinct(CommunityReport.target_id)))
                              .where(CommunityReport.status == "open").group_by(CommunityReport.target_type)).all())
    msgs = db.scalar(select(func.count(func.distinct(ChatReport.message_id))).where(ChatReport.status == "open")) or 0
    out = {"post": by_type.get("post", 0), "comment": by_type.get("comment", 0), "message": msgs}
    return {**out, "total": sum(out.values())}


def _groups(db: Session, status: str, target_type: str | None) -> list[dict]:
    groups: dict[tuple, dict] = {}

    def add(tt, tid, r):
        g = groups.setdefault((tt, tid), {"target_type": tt, "target_id": str(tid), "report_count": 0,
                                           "reasons": defaultdict(int), "first_at": r.created_at, "last_at": r.created_at,
                                           "report_ids": []})
        g["report_count"] += 1
        g["reasons"][r.reason] += 1
        g["first_at"], g["last_at"] = min(g["first_at"], r.created_at), max(g["last_at"], r.created_at)
        g["report_ids"].append(r)

    if target_type in (None, "post", "comment"):
        q = select(CommunityReport).where(CommunityReport.status == status)
        if target_type:
            q = q.where(CommunityReport.target_type == target_type)
        for r in db.scalars(q.order_by(CommunityReport.created_at.desc()).limit(2000)):
            add(r.target_type, r.target_id, r)
    if target_type in (None, "message"):
        for r in db.scalars(select(ChatReport).where(ChatReport.status == status).order_by(ChatReport.created_at.desc()).limit(2000)):
            add("message", r.message_id, r)
    return sorted(groups.values(), key=lambda g: (g["report_count"] if status == "open" else 0, g["last_at"]), reverse=True)


def _authors(db: Session, ids: set) -> dict:
    rows = db.execute(select(User.id, User.email, User.is_blocked, UserProfile.name, UserProfile.username)
                      .join(UserProfile, UserProfile.user_id == User.id).where(User.id.in_(ids))).all() if ids else []
    return {r.id: {"id": str(r.id), "name": r.name, "username": r.username, "email": r.email, "is_blocked": r.is_blocked}
            for r in rows}


def _content(db: Session, tt: str, tid) -> tuple[dict | None, object | None]:
    if tt == "post":
        p = db.get(CommunityPost, tid)
        return (p and {"title": p.title, "body": (p.description or "")[:400], "status": p.status, "author_id": p.user_id,
                       "link": f"/app/comunidade/post/{p.id}", "created_at": _iso(p.created_at)}), p
    if tt == "comment":
        c = db.get(CommunityComment, tid)
        return (c and {"title": "Comentário", "body": c.body[:400], "author_id": c.user_id,
                       "status": "removed" if c.status == "removed" else ("deleted" if c.deleted_at else "active"),
                       "link": f"/app/comunidade/post/{c.post_id}", "created_at": _iso(c.created_at)}), c
    m = db.get(ChatMessage, tid)
    if not m:
        return None, None
    room = db.get(ChatRoom, m.room_id)
    return {"title": f"Mensagem em #{room.name if room else '?'}", "body": m.body[:400], "author_id": m.user_id,
            "status": "removed" if m.status == "removed" else ("deleted" if m.deleted_at else "active"),
            "link": f"/app/comunidade?aba=chat&sala={room.slug}" if room else None, "created_at": _iso(m.created_at)}, m


def queue(db: Session, status: str, target_type: str | None, limit: int, offset: int) -> dict:
    groups = _groups(db, status, target_type)
    page = groups[offset:offset + limit]
    contents = {}
    for g in page:
        contents[(g["target_type"], g["target_id"])] = _content(db, g["target_type"], g["report_ids"][0].target_id
                                                                if g["target_type"] != "message" else g["report_ids"][0].message_id)[0]
    reporter_ids = {r.reporter_id for g in page for r in g["report_ids"]}
    author_ids = {c["author_id"] for c in contents.values() if c}
    people = _authors(db, reporter_ids | author_ids)
    items = []
    for g in page:
        c = contents[(g["target_type"], g["target_id"])]
        items.append({
            "target_type": g["target_type"], "target_id": g["target_id"], "report_count": g["report_count"],
            "reasons": dict(g["reasons"]), "first_at": _iso(g["first_at"]), "last_at": _iso(g["last_at"]),
            "content": c and {k: v for k, v in c.items() if k != "author_id"},
            "author": c and people.get(c["author_id"]),
            "reports": [{"reason": r.reason, "details": r.details, "created_at": _iso(r.created_at), "status": r.status,
                         "reporter": (people.get(r.reporter_id) or {}).get("name")} for r in g["report_ids"][:20]],
        })
    return {"items": items, "total": len(groups), "summary": summary(db)}


def resolve(db: Session, admin: User, target_type: str, target_id, action: str, reason: str, block_author: bool,
            ip: str | None) -> dict:
    if target_type not in TARGETS:
        raise HTTPException(422, "Tipo inválido")
    content, obj = _content(db, target_type, target_id)
    if not obj:
        raise HTTPException(404, "Conteúdo não encontrado")
    author_id = content["author_id"]
    removed = False
    if action == "remove" and content["status"] == "active":
        removed = True
        if target_type == "post":
            obj.status, obj.removed_reason = "removed", reason[:500]
            db.commit()
        elif target_type == "comment":
            community_svc.delete_comment(db, admin, obj)
        else:
            chat_svc.delete(db, admin, obj)
    new_status = "resolved" if action == "remove" else "dismissed"
    now = utcnow()
    if target_type == "message":
        n = db.execute(update(ChatReport).where(ChatReport.message_id == target_id, ChatReport.status == "open")
                       .values(status=new_status, resolved_by=admin.id, resolved_at=now)).rowcount
    else:
        n = db.execute(update(CommunityReport).where(CommunityReport.target_type == target_type,
                                                     CommunityReport.target_id == target_id, CommunityReport.status == "open")
                       .values(status=new_status, resolved_by=admin.id, resolved_at=now)).rowcount
    blocked = False
    if block_author and action == "remove":
        author = db.get(User, author_id)
        if author and author.role != "admin" and not author.is_blocked:
            author.is_blocked, author.blocked_reason = True, f"Moderação: {reason}"[:1000]
            author.token_version += 1
            blocked = True
            audit(db, actor_id=admin.id, action="user.block", target_type="user", target_id=author.id, reason=reason, ip=ip)
    audit(db, actor_id=admin.id, action=f"moderation.{action}", target_type=f"community_{target_type}"
          if target_type != "message" else "chat_message", target_id=obj.id, reason=reason,
          data={"reports_closed": n, "content_removed": removed, "author_blocked": blocked}, ip=ip)
    if removed:
        what = {"post": "Sua publicação", "comment": "Seu comentário", "message": "Sua mensagem no bate-papo"}[target_type]
        notify(db, author_id, "moderation", f"{what} foi removida pela moderação" if target_type != "comment"
               else "Seu comentário foi removido pela moderação", f"Motivo: {reason}"[:500], None,
               dedupe_key=f"moderation:{target_type}:{obj.id}")
    db.commit()
    return {"reports_closed": n, "content_removed": removed, "author_blocked": blocked}


def restore_post(db: Session, admin: User, post_id, reason: str, ip: str | None) -> None:
    p = db.get(CommunityPost, post_id)
    if not p or p.status != "removed":
        raise HTTPException(404, "Publicação removida não encontrada")
    p.status, p.removed_reason = "active", None
    audit(db, actor_id=admin.id, action="moderation.restore", target_type="community_post", target_id=p.id, reason=reason, ip=ip)
    notify(db, p.user_id, "moderation", "Sua publicação foi restaurada", f"Motivo: {reason}"[:500], f"/app/comunidade/post/{p.id}",
           dedupe_key=f"moderation:restore:{p.id}:{utcnow().isoformat()}")
    db.commit()
