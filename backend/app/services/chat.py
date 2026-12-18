"""Regras do bate-papo. Nunca consome créditos. Toda permissão é checada aqui/no backend."""
import io
import ipaddress
import logging
import re
import socket
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urljoin, urlparse

import httpx
from fastapi import HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import (
    ChatMessage,
    ChatMessageAttachment,
    ChatMessageReaction,
    ChatMessageRead,
    ChatReport,
    ChatRoom,
    ChatRoomMember,
    User,
    UserBlock,
    UserProfile,
    utcnow,
)
from app.providers import registry
from app.services.community import clean_text, rate_check
from app.services.notifications import notify
from app.services.realtime import hub

log = logging.getLogger("chat")
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

DEFAULT_ROOMS = [
    ("geral", "Geral", "Conversas gerais da comunidade CLIPIA.", "message-circle"),
    ("criacao-de-clipes", "Criação de Clipes", "Dicas, cortes e estratégias para vídeos curtos.", "scissors"),
    ("animacao-3d", "Animação 3D", "Personagens, cenários e estilos de animação.", "box"),
    ("inteligencia-artificial", "Inteligência Artificial", "Prompts, modelos e novidades de IA.", "sparkles"),
    ("ajuda-e-suporte", "Ajuda e Suporte", "Tire dúvidas e ajude outros criadores.", "life-buoy"),
    ("ideias-e-sugestoes", "Ideias e Sugestões", "Sugira melhorias para a CLIPIA.", "lightbulb"),
]
ALLOWED_EMOJIS = ("👍", "❤️", "😂", "😮", "😢", "🔥", "🎉", "👏")
ROOM_ICONS = ("message-circle", "scissors", "box", "sparkles", "life-buoy", "lightbulb", "megaphone", "video", "users",
              "palette", "music", "rocket", "hash")
URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
IMAGE_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp", "GIF": "image/gif"}


# ---------------------------------------------------------------- salas
def ensure_rooms(db: Session) -> None:
    if db.scalar(select(func.count()).select_from(ChatRoom)):
        return
    for i, (slug, name, desc, icon) in enumerate(DEFAULT_ROOMS):
        db.add(ChatRoom(slug=slug, name=name, description=desc, icon=icon, sort=i))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()


def get_room(db: Session, room_id) -> ChatRoom:
    room = db.get(ChatRoom, room_id)
    if not room or room.deleted_at:
        raise HTTPException(404, "Sala não encontrada")
    return room


def can_post(room: ChatRoom, user: User) -> bool:
    if room.is_archived:
        return False
    return room.access == "public" or user.role == "admin"


def ensure_member(db: Session, room: ChatRoom, user: User) -> None:
    if db.scalar(select(ChatRoomMember.id).where(ChatRoomMember.room_id == room.id, ChatRoomMember.user_id == user.id)):
        return
    try:
        with db.begin_nested():
            db.add(ChatRoomMember(room_id=room.id, user_id=user.id))
            db.flush()
    except IntegrityError:
        pass


def rooms_for(db: Session, user: User) -> list[dict]:
    ensure_rooms(db)
    rooms = list(db.scalars(select(ChatRoom).where(ChatRoom.deleted_at.is_(None))
                            .order_by(ChatRoom.is_archived, ChatRoom.sort, ChatRoom.name)))
    ids = [r.id for r in rooms]
    members = dict(db.execute(select(ChatRoomMember.room_id, func.count()).where(ChatRoomMember.room_id.in_(ids))
                              .group_by(ChatRoomMember.room_id)).all())
    mine = set(db.scalars(select(ChatRoomMember.room_id).where(ChatRoomMember.user_id == user.id)))
    reads = dict(db.execute(select(ChatMessageRead.room_id, ChatMessageRead.last_read_at)
                            .where(ChatMessageRead.user_id == user.id)).all())
    last = dict(db.execute(select(ChatMessage.room_id, func.max(ChatMessage.created_at))
                           .where(ChatMessage.room_id.in_(ids), ChatMessage.deleted_at.is_(None)).group_by(ChatMessage.room_id)).all())
    blocked = blocked_ids(db, user)
    out = []
    for r in rooms:
        unread = 0
        if r.id in mine:
            q = select(func.count()).select_from(ChatMessage).where(
                ChatMessage.room_id == r.id, ChatMessage.user_id != user.id, ChatMessage.deleted_at.is_(None))
            if blocked:
                q = q.where(ChatMessage.user_id.not_in(blocked))
            if reads.get(r.id):
                q = q.where(ChatMessage.created_at > reads[r.id])
            unread = min(db.scalar(q) or 0, 99)
        out.append({"id": r.id, "slug": r.slug, "name": r.name, "description": r.description, "icon": r.icon,
                    "access": r.access, "is_archived": r.is_archived, "member_count": members.get(r.id, 0),
                    "online_count": len(hub.online_users(str(r.id))), "unread_count": unread,
                    "last_message_at": last.get(r.id), "is_member": r.id in mine, "can_post": can_post(r, user)})
    return out


def mark_read(db: Session, room: ChatRoom, user: User) -> None:
    row = db.scalar(select(ChatMessageRead).where(ChatMessageRead.room_id == room.id, ChatMessageRead.user_id == user.id))
    # Ponteiro = última mensagem existente (não o relógio): evita perder mensagens com o mesmo timestamp.
    pointer = db.scalar(select(func.max(ChatMessage.created_at)).where(ChatMessage.room_id == room.id)) or EPOCH
    if row:
        row.last_read_at = pointer
    else:
        try:
            with db.begin_nested():
                db.add(ChatMessageRead(room_id=room.id, user_id=user.id, last_read_at=pointer))
                db.flush()
        except IntegrityError:
            pass
    db.commit()


# ---------------------------------------------------------------- bloqueios
def blocked_ids(db: Session, user: User) -> set:
    return set(db.scalars(select(UserBlock.blocked_id).where(UserBlock.blocker_id == user.id)))


def set_block(db: Session, user: User, target_id, on: bool) -> None:
    if target_id == user.id:
        raise HTTPException(422, "Você não pode bloquear a si mesmo")
    if not db.get(User, target_id):
        raise HTTPException(404, "Usuário não encontrado")
    row = db.scalar(select(UserBlock).where(UserBlock.blocker_id == user.id, UserBlock.blocked_id == target_id))
    if on and not row:
        try:
            with db.begin_nested():
                db.add(UserBlock(blocker_id=user.id, blocked_id=target_id))
                db.flush()
        except IntegrityError:
            pass
    elif not on and row:
        db.delete(row)
    db.commit()


# ---------------------------------------------------------------- serialização (independente de quem vê → serve p/ broadcast)
def serialize(db: Session, msgs: list[ChatMessage]) -> list[dict]:
    if not msgs:
        return []
    ids = [m.id for m in msgs]
    reply_ids = {m.reply_to_id for m in msgs if m.reply_to_id}
    replies = {r.id: r for r in db.scalars(select(ChatMessage).where(ChatMessage.id.in_(reply_ids)))} if reply_ids else {}
    user_ids = {m.user_id for m in msgs} | {r.user_id for r in replies.values()}
    profiles = {p.user_id: p for p in db.scalars(select(UserProfile).where(UserProfile.user_id.in_(user_ids)))}
    reactions: dict = {}
    for mid, emoji, uid in db.execute(select(ChatMessageReaction.message_id, ChatMessageReaction.emoji, ChatMessageReaction.user_id)
                                      .where(ChatMessageReaction.message_id.in_(ids)).order_by(ChatMessageReaction.created_at)):
        reactions.setdefault(mid, {}).setdefault(emoji, []).append(str(uid))
    atts: dict = {}
    storage = registry.get_storage()
    ttl = get_settings().SIGNED_URL_TTL_SECONDS
    for a in db.scalars(select(ChatMessageAttachment).where(ChatMessageAttachment.message_id.in_(ids))
                        .order_by(ChatMessageAttachment.created_at)):
        atts.setdefault(a.message_id, []).append({
            "id": str(a.id), "kind": a.kind, "content_type": a.content_type, "size_bytes": a.size_bytes,
            "width": a.width, "height": a.height, "url": storage.signed_url(a.storage_key, ttl)})

    def author(uid):
        p = profiles.get(uid)
        return {"id": str(uid), "name": p.name if p else "Usuário", "username": p.username if p else None,
                "avatar_url": p.avatar_url if p else None}

    out = []
    for m in msgs:
        deleted = m.deleted_at is not None
        reply = None
        if m.reply_to_id and m.reply_to_id in replies:
            r = replies[m.reply_to_id]
            reply = {"id": str(r.id), "author": author(r.user_id)["name"], "author_id": str(r.user_id),
                     "body": "" if r.deleted_at else r.body[:160], "deleted": r.deleted_at is not None}
        out.append({
            "id": str(m.id), "room_id": str(m.room_id), "author": author(m.user_id),
            "body": "" if deleted else m.body, "created_at": m.created_at.isoformat(),
            "edited_at": m.edited_at.isoformat() if m.edited_at else None, "deleted": deleted,
            "removed_by_moderation": m.status == "removed", "reply_to": reply,
            "reactions": [] if deleted else [{"emoji": e, "count": len(u), "user_ids": u[:50]}
                                              for e, u in reactions.get(m.id, {}).items()],
            "attachments": [] if deleted else atts.get(m.id, []),
            "link_preview": None if deleted else m.meta.get("link_preview"),
        })
    return out


def history(db: Session, room: ChatRoom, before_id=None, limit: int = 50) -> tuple[list[dict], bool]:
    q = select(ChatMessage).where(ChatMessage.room_id == room.id)
    if before_id:
        ref = db.get(ChatMessage, before_id)
        if not ref or ref.room_id != room.id:
            raise HTTPException(404, "Mensagem não encontrada")
        q = q.where((ChatMessage.created_at < ref.created_at) |
                    ((ChatMessage.created_at == ref.created_at) & (ChatMessage.id < ref.id)))
    rows = list(db.scalars(q.order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(limit + 1)))
    has_more = len(rows) > limit
    rows = list(reversed(rows[:limit]))
    return serialize(db, rows), has_more


# ---------------------------------------------------------------- mensagens
def _check_spam(db: Session, user: User, room: ChatRoom, body: str) -> None:
    s = get_settings()
    rate_check(user, "chat_msg", s.CHAT_MESSAGES_PER_MINUTE)
    if body and len(URL_RE.findall(body)) > s.CHAT_MAX_LINKS_PER_MESSAGE:
        raise HTTPException(422, f"Máximo de {s.CHAT_MAX_LINKS_PER_MESSAGE} links por mensagem")
    if body:
        since = utcnow() - timedelta(seconds=s.CHAT_DUPLICATE_WINDOW_SECONDS)
        dup = db.scalar(select(ChatMessage.id).where(ChatMessage.user_id == user.id, ChatMessage.room_id == room.id,
                                                     ChatMessage.body == body, ChatMessage.created_at >= since,
                                                     ChatMessage.deleted_at.is_(None)).limit(1))
        if dup:
            raise HTTPException(429, "Mensagem repetida. Aguarde antes de enviar novamente.")


def send(db: Session, user: User, room: ChatRoom, body: str, reply_to_id=None, attachment_ids=()) -> ChatMessage:
    s = get_settings()
    if not can_post(room, user):
        raise HTTPException(403, "Esta sala não aceita novas mensagens")
    body = clean_text(body or "", s.CHAT_MAX_MESSAGE_CHARS)
    attachment_ids = list(dict.fromkeys(attachment_ids or ()))
    if len(attachment_ids) > s.CHAT_MAX_ATTACHMENTS:
        raise HTTPException(422, f"Máximo de {s.CHAT_MAX_ATTACHMENTS} anexos por mensagem")
    if not body and not attachment_ids:
        raise HTTPException(422, "Mensagem vazia")
    _check_spam(db, user, room, body)
    reply = None
    if reply_to_id:
        reply = db.get(ChatMessage, reply_to_id)
        if not reply or reply.room_id != room.id:
            raise HTTPException(404, "Mensagem respondida não encontrada")
    atts = []
    if attachment_ids:
        atts = list(db.scalars(select(ChatMessageAttachment).where(ChatMessageAttachment.id.in_(attachment_ids))))
        if len(atts) != len(attachment_ids) or any(a.user_id != user.id or a.room_id != room.id or a.message_id for a in atts):
            raise HTTPException(422, "Anexo inválido")
    ensure_member(db, room, user)
    msg = ChatMessage(room_id=room.id, user_id=user.id, body=body, reply_to_id=reply.id if reply else None, meta={})
    db.add(msg)
    db.flush()
    for a in atts:
        a.message_id = msg.id
    if reply and reply.user_id != user.id and not reply.deleted_at:
        notify(db, reply.user_id, "chat_reply", "Nova resposta no bate-papo",
               f"{user.profile.name} respondeu sua mensagem em #{room.name}.", f"/app/comunidade?aba=chat&sala={room.slug}",
               dedupe_key=f"chat_reply:{msg.id}")
    _notify_mentions(db, user, room, msg, skip={reply.user_id} if reply else set())
    db.commit()
    mark_read(db, room, user)
    payload = serialize(db, [msg])[0]
    hub.publish({"type": "message.created", "room_id": str(room.id), "message": payload})
    hub.publish({"type": "room.activity", "scope": "global", "room_id_ref": str(room.id), "author_id": str(user.id)})
    return msg


MENTION_RE = re.compile(r"(?<![\w@])@([a-z0-9_.]{3,30})", re.IGNORECASE)
MAX_MENTIONS = 5


def _notify_mentions(db: Session, author: User, room: ChatRoom, msg: ChatMessage, skip: set) -> None:
    names = list(dict.fromkeys(m.lower().rstrip(".") for m in MENTION_RE.findall(msg.body or "")))[:MAX_MENTIONS]
    if not names:
        return
    rows = db.execute(select(UserProfile.user_id).join(User, User.id == UserProfile.user_id)
                      .where(func.lower(UserProfile.username).in_(names), User.is_blocked.is_(False))).all()
    targets = {r[0] for r in rows} - {author.id} - skip
    if not targets:
        return
    blockers = set(db.scalars(select(UserBlock.blocker_id).where(UserBlock.blocked_id == author.id, UserBlock.blocker_id.in_(targets))))
    for uid_ in targets - blockers:
        notify(db, uid_, "chat_mention", "Você foi mencionado no bate-papo",
               f"{author.profile.name} mencionou você em #{room.name}.", f"/app/comunidade?aba=chat&sala={room.slug}",
               dedupe_key=f"chat_mention:{msg.id}")


def get_message(db: Session, message_id) -> ChatMessage:
    m = db.get(ChatMessage, message_id)
    if not m:
        raise HTTPException(404, "Mensagem não encontrada")
    get_room(db, m.room_id)
    return m


def _broadcast_update(db: Session, m: ChatMessage, kind: str = "message.updated") -> dict:
    payload = serialize(db, [m])[0]
    hub.publish({"type": kind, "room_id": str(m.room_id), "message": payload})
    return payload


def edit(db: Session, user: User, m: ChatMessage, body: str) -> dict:
    if m.user_id != user.id or m.deleted_at:
        raise HTTPException(403, "Você só pode editar suas próprias mensagens")
    body = clean_text(body, get_settings().CHAT_MAX_MESSAGE_CHARS)
    if not body:
        raise HTTPException(422, "Mensagem vazia")
    if len(URL_RE.findall(body)) > get_settings().CHAT_MAX_LINKS_PER_MESSAGE:
        raise HTTPException(422, "Links demais na mensagem")
    if body != m.body:
        m.body = body
        m.edited_at = utcnow()
        m.meta = {k: v for k, v in (m.meta or {}).items() if k != "link_preview"}
        db.commit()
    return _broadcast_update(db, m)


def delete(db: Session, actor: User, m: ChatMessage) -> dict:
    """Soft delete: o conteúdo some para todos, mas fica retido para moderação/denúncias."""
    if m.deleted_at:
        return serialize(db, [m])[0]
    if m.user_id == actor.id:
        pass
    elif actor.role == "admin":
        m.status = "removed"
    else:
        raise HTTPException(403, "Sem permissão para excluir esta mensagem")
    m.deleted_at = utcnow()
    m.deleted_by = actor.id
    db.commit()
    return _broadcast_update(db, m, "message.deleted")


def toggle_reaction(db: Session, user: User, m: ChatMessage, emoji: str) -> dict:
    if emoji not in ALLOWED_EMOJIS:
        raise HTTPException(422, "Reação não permitida")
    if m.deleted_at:
        raise HTTPException(409, "Mensagem excluída")
    rate_check(user, "chat_react", 60)
    row = db.scalar(select(ChatMessageReaction).where(ChatMessageReaction.message_id == m.id,
                                                      ChatMessageReaction.user_id == user.id, ChatMessageReaction.emoji == emoji))
    if row:
        db.delete(row)
    else:
        try:
            with db.begin_nested():
                db.add(ChatMessageReaction(message_id=m.id, user_id=user.id, emoji=emoji))
                db.flush()
        except IntegrityError:
            pass
    db.commit()
    return _broadcast_update(db, m, "reaction.updated")


def report(db: Session, user: User, m: ChatMessage, reason: str, details: str | None) -> None:
    if m.user_id == user.id:
        raise HTTPException(422, "Você não pode denunciar sua própria mensagem")
    try:
        with db.begin_nested():
            db.add(ChatReport(reporter_id=user.id, message_id=m.id, reason=reason,
                              details=clean_text(details or "", 1000) or None))
            db.flush()
    except IntegrityError:
        return
    db.commit()


# ---------------------------------------------------------------- anexos
def _sniff_video(head: bytes) -> str | None:
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "video/mp4"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "video/webm"
    return None


def upload_attachment(db: Session, user: User, room: ChatRoom, file: UploadFile) -> ChatMessageAttachment:
    """Valida pelo conteúdo (não pela extensão). Imagens são reprocessadas: remove metadados e payloads embutidos."""
    from PIL import Image, UnidentifiedImageError

    s = get_settings()
    if not can_post(room, user):
        raise HTTPException(403, "Esta sala não aceita novas mensagens")
    rate_check(user, "chat_upload", s.CHAT_UPLOADS_PER_MINUTE)
    max_bytes = max(s.CHAT_MAX_IMAGE_MB, s.CHAT_MAX_VIDEO_MB) * 1024 * 1024
    data = io.BytesIO()
    while chunk := file.file.read(1024 * 1024):
        data.write(chunk)
        if data.tell() > max_bytes:
            raise HTTPException(413, "Arquivo muito grande")
    raw = data.getvalue()
    if not raw:
        raise HTTPException(422, "Arquivo vazio")
    ext, width, height = None, None, None
    video_type = _sniff_video(raw[:64])
    if video_type:
        if len(raw) > s.CHAT_MAX_VIDEO_MB * 1024 * 1024:
            raise HTTPException(413, f"Vídeos até {s.CHAT_MAX_VIDEO_MB} MB")
        kind, content_type, ext, out = "video", video_type, ".mp4" if video_type == "video/mp4" else ".webm", raw
    else:
        if len(raw) > s.CHAT_MAX_IMAGE_MB * 1024 * 1024:
            raise HTTPException(413, f"Imagens até {s.CHAT_MAX_IMAGE_MB} MB")
        try:
            Image.MAX_IMAGE_PIXELS = 40_000_000
            with Image.open(io.BytesIO(raw)) as probe:
                probe.verify()
            img = Image.open(io.BytesIO(raw))
            fmt = img.format
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError):
            raise HTTPException(422, "Formato não suportado. Envie JPG, PNG, WEBP, GIF, MP4 ou WEBM.") from None
        if fmt not in IMAGE_FORMATS:
            raise HTTPException(422, "Formato de imagem não suportado")
        width, height = img.size
        kind, content_type = "image", IMAGE_FORMATS[fmt]
        ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}[fmt]
        if fmt == "GIF":
            out = raw  # preserva animação; já validado pelo decoder
        else:
            buf = io.BytesIO()
            clean = img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") and fmt != "JPEG" else "RGB")
            clean.save(buf, format=fmt, quality=90) if fmt != "PNG" else clean.save(buf, format=fmt, optimize=True)
            out = buf.getvalue()
    key = f"chat/{room.id}/{user.id}/{uuid.uuid4().hex}{ext}"
    with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
        tmp.write(out)
        path = tmp.name
    try:
        registry.get_storage().put_file(path, key, content_type)
    finally:
        import os

        os.unlink(path)
    att = ChatMessageAttachment(user_id=user.id, room_id=room.id, kind=kind, storage_key=key, content_type=content_type,
                                size_bytes=len(out), width=width, height=height,
                                original_name=clean_text(file.filename or "", 200) or None)
    db.add(att)
    db.commit()
    return att


# ---------------------------------------------------------------- pré-visualização de links (anti-SSRF)
def _public_ip(host: str) -> str | None:
    """IP público do host (todos os endereços resolvidos precisam ser públicos); None se algum não for."""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return None
    ips = [ipaddress.ip_address(info[4][0]) for info in infos]
    if not ips or any(ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
                      or ip.is_unspecified for ip in ips):
        return None
    return str(ips[0])


def _pinned(parsed, ip: str) -> tuple[str, dict, dict]:
    """Conecta no IP já validado (sem nova resolução de DNS: evita DNS rebinding), mantendo Host e SNI originais."""
    host = f"[{ip}]" if ":" in ip else ip
    netloc = f"{host}:{parsed.port}" if parsed.port else host
    url = parsed._replace(netloc=netloc).geturl()
    host_header = parsed.hostname + (f":{parsed.port}" if parsed.port else "")
    ext = {"sni_hostname": parsed.hostname} if parsed.scheme == "https" else {}
    return url, {"Host": host_header}, ext


def _meta(html: str, prop: str) -> str | None:
    for pattern in (rf'<meta[^>]+(?:property|name)=["\']{prop}["\'][^>]+content=["\']([^"\']+)["\']',
                    rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{prop}["\']'):
        m = re.search(pattern, html, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return None


def fetch_preview(url: str) -> dict | None:
    import html as htmllib

    current = url
    with httpx.Client(timeout=3.0, follow_redirects=False, headers={"User-Agent": "CLIPIA-LinkPreview/1.0"}) as client:
        for _ in range(3):
            parsed = urlparse(current)
            ip = parsed.scheme in ("http", "https") and parsed.hostname and _public_ip(parsed.hostname)
            if not ip:
                return None
            target, headers, ext = _pinned(parsed, ip)
            with client.stream("GET", target, headers=headers, extensions=ext) as resp:
                if resp.is_redirect and resp.headers.get("location"):
                    current = urljoin(current, resp.headers["location"])
                    continue
                if resp.status_code != 200 or "text/html" not in resp.headers.get("content-type", ""):
                    return None
                body = b""
                for chunk in resp.iter_bytes():
                    body += chunk
                    if len(body) > 512 * 1024:
                        break
            text = body.decode("utf-8", "ignore")
            title = _meta(text, "og:title") or (re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S) or [None, None])[1]
            if not title:
                return None
            image = _meta(text, "og:image")
            image = urljoin(current, image) if image and urlparse(urljoin(current, image)).scheme == "https" else None
            desc = _meta(text, "og:description") or _meta(text, "description")
            return {"url": url, "title": htmllib.unescape(title.strip())[:200],
                    "description": htmllib.unescape(desc)[:300] if desc else None, "image": image,
                    "site": urlparse(current).hostname}
    return None


def attach_link_preview(message_id: str) -> None:
    """Executado após a resposta (BackgroundTasks). Atualiza a mensagem e avisa a sala."""
    if not get_settings().CHAT_LINK_PREVIEW_ENABLED:
        return
    db = SessionLocal()
    try:
        m = db.get(ChatMessage, uuid.UUID(message_id))
        if not m or m.deleted_at:
            return
        urls = URL_RE.findall(m.body or "")
        if not urls:
            return
        try:
            preview = fetch_preview(urls[0].rstrip(".,;!?)"))
        except Exception:
            log.info("Pré-visualização indisponível para %s", urls[0])
            return
        if preview and not m.deleted_at:
            m.meta = {**(m.meta or {}), "link_preview": preview}
            db.commit()
            _broadcast_update(db, m)
    finally:
        db.close()
