"""Bate-papo: salas, mensagens, reações, anexos, leitura, presença, bloqueios, denúncias e WebSocket."""
import asyncio
import json
import re
import time
import uuid

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Request, Response, UploadFile, WebSocket
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect, WebSocketState

from app.core.config import get_settings
from app.core.db import SessionLocal, get_db
from app.core.deps import admin_user, current_user
from app.core.ratelimit import client_ip
from app.core.security import decode_access_token
from app.models import ChatRoom, User, UserBlock, UserProfile
from app.services import audit, chat
from app.services.realtime import Connection, hub

router = APIRouter(prefix="/chat", tags=["chat"])


class MessageIn(BaseModel):
    body: str = Field(default="", max_length=8000)
    reply_to_id: uuid.UUID | None = None
    attachment_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)


class EditIn(BaseModel):
    body: str = Field(min_length=1, max_length=8000)


class ReactionIn(BaseModel):
    emoji: str = Field(min_length=1, max_length=16)


class ChatReportIn(BaseModel):
    reason: str = Field(pattern="^(spam|ofensivo|assedio|violencia|sexual|golpe|outro)$")
    details: str | None = Field(default=None, max_length=1000)


class RoomIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    description: str = Field(default="", max_length=300)
    icon: str = Field(default="message-circle", max_length=32)
    access: str = Field(default="public", pattern="^(public|readonly)$")
    sort: int = Field(default=100, ge=0, le=10000)


class RoomUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=60)
    description: str | None = Field(default=None, max_length=300)
    icon: str | None = Field(default=None, max_length=32)
    access: str | None = Field(default=None, pattern="^(public|readonly)$")
    sort: int | None = Field(default=None, ge=0, le=10000)
    is_archived: bool | None = None


def _ip(request: Request) -> str | None:
    return client_ip(request)


# ---------------------------------------------------------------- configuração
@router.get("/config")
def config(_: User = Depends(current_user)):
    s = get_settings()
    return {"emojis": list(chat.ALLOWED_EMOJIS), "icons": list(chat.ROOM_ICONS), "max_chars": s.CHAT_MAX_MESSAGE_CHARS,
            "max_attachments": s.CHAT_MAX_ATTACHMENTS, "max_image_mb": s.CHAT_MAX_IMAGE_MB, "max_video_mb": s.CHAT_MAX_VIDEO_MB,
            "presence_ttl_seconds": s.CHAT_PRESENCE_TTL_SECONDS}


# ---------------------------------------------------------------- salas
@router.get("/rooms")
def rooms(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return chat.rooms_for(db, user)


def _slug(name: str, db: Session) -> str:
    import unicodedata

    base = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()).strip("-")[:32] or "sala"
    slug, i = base, 2
    while db.scalar(select(ChatRoom.id).where(ChatRoom.slug == slug)):
        slug, i = f"{base}-{i}", i + 1
    return slug


@router.post("/rooms", status_code=201)
def create_room(data: RoomIn, request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    if data.icon not in chat.ROOM_ICONS:
        raise HTTPException(422, "Ícone inválido")
    room = ChatRoom(slug=_slug(data.name, db), name=data.name.strip(), description=data.description.strip(), icon=data.icon,
                    access=data.access, sort=data.sort, created_by=admin.id)
    db.add(room)
    db.flush()
    audit.audit(db, actor_id=admin.id, action="chat.room_create", target_type="chat_room", target_id=room.id,
                data={"name": room.name}, ip=_ip(request))
    db.commit()
    hub.publish({"type": "room.updated", "scope": "global"})
    return {"id": room.id, "slug": room.slug}


@router.patch("/rooms/{room_id}")
def update_room(room_id: uuid.UUID, data: RoomUpdateIn, request: Request, admin: User = Depends(admin_user),
                db: Session = Depends(get_db)):
    room = chat.get_room(db, room_id)
    values = data.model_dump(exclude_none=True)
    if "icon" in values and values["icon"] not in chat.ROOM_ICONS:
        raise HTTPException(422, "Ícone inválido")
    for k, v in values.items():
        setattr(room, k, v.strip() if isinstance(v, str) else v)
    audit.audit(db, actor_id=admin.id, action="chat.room_update", target_type="chat_room", target_id=room.id,
                data=values, ip=_ip(request))
    db.commit()
    hub.publish({"type": "room.updated", "scope": "global"})
    return {"ok": True}


@router.delete("/rooms/{room_id}", status_code=204)
def delete_room(room_id: uuid.UUID, request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    room = chat.get_room(db, room_id)
    from app.models import utcnow

    room.deleted_at = utcnow()
    audit.audit(db, actor_id=admin.id, action="chat.room_delete", target_type="chat_room", target_id=room.id, ip=_ip(request))
    db.commit()
    hub.publish({"type": "room.updated", "scope": "global"})
    return Response(status_code=204)


@router.get("/rooms/{room_id}/messages")
def messages(room_id: uuid.UUID, before: uuid.UUID | None = None, limit: int = Query(50, ge=1, le=100),
             user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = chat.get_room(db, room_id)
    items, has_more = chat.history(db, room, before, limit)
    return {"items": items, "has_more": has_more}


@router.post("/rooms/{room_id}/messages", status_code=201)
def send(room_id: uuid.UUID, data: MessageIn, background: BackgroundTasks, user: User = Depends(current_user),
         db: Session = Depends(get_db)):
    room = chat.get_room(db, room_id)
    msg = chat.send(db, user, room, data.body, data.reply_to_id, data.attachment_ids)
    if chat.URL_RE.search(msg.body or ""):
        background.add_task(chat.attach_link_preview, str(msg.id))
    return chat.serialize(db, [msg])[0]


@router.post("/rooms/{room_id}/read", status_code=204)
def read(room_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = chat.get_room(db, room_id)
    chat.ensure_member(db, room, user)
    chat.mark_read(db, room, user)
    return Response(status_code=204)


@router.get("/rooms/{room_id}/online")
def online(room_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = chat.get_room(db, room_id)
    ids = []
    for raw in hub.online_users(str(room.id)):
        try:
            ids.append(uuid.UUID(raw))
        except ValueError:
            continue
    if not ids:
        return {"items": []}
    rows = db.scalars(select(UserProfile).where(UserProfile.user_id.in_(ids)).order_by(UserProfile.name).limit(200))
    return {"items": [{"id": p.user_id, "name": p.name, "username": p.username, "avatar_url": p.avatar_url} for p in rows]}


@router.post("/rooms/{room_id}/attachments", status_code=201)
def upload(room_id: uuid.UUID, file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = chat.get_room(db, room_id)
    a = chat.upload_attachment(db, user, room, file)
    return {"id": a.id, "kind": a.kind, "content_type": a.content_type, "size_bytes": a.size_bytes,
            "width": a.width, "height": a.height}


# ---------------------------------------------------------------- mensagens
@router.patch("/messages/{message_id}")
def edit(message_id: uuid.UUID, data: EditIn, background: BackgroundTasks, user: User = Depends(current_user),
         db: Session = Depends(get_db)):
    m = chat.get_message(db, message_id)
    out = chat.edit(db, user, m, data.body)
    if chat.URL_RE.search(m.body or ""):
        background.add_task(chat.attach_link_preview, str(m.id))
    return out


@router.delete("/messages/{message_id}")
def delete(message_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = chat.get_message(db, message_id)
    moderation = m.user_id != user.id and user.role == "admin"
    out = chat.delete(db, user, m)
    if moderation:
        audit.audit(db, actor_id=user.id, action="chat.message_remove", target_type="chat_message", target_id=m.id,
                    reason="moderação", ip=_ip(request))
        db.commit()
    return out


@router.post("/messages/{message_id}/reactions")
def react(message_id: uuid.UUID, data: ReactionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return chat.toggle_reaction(db, user, chat.get_message(db, message_id), data.emoji)


@router.post("/messages/{message_id}/report", status_code=204)
def report(message_id: uuid.UUID, data: ChatReportIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    chat.report(db, user, chat.get_message(db, message_id), data.reason, data.details)
    return Response(status_code=204)


# ---------------------------------------------------------------- bloqueios
@router.get("/blocks")
def blocks(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(UserBlock.blocked_id, UserProfile.name).join(UserProfile, UserProfile.user_id == UserBlock.blocked_id)
                      .where(UserBlock.blocker_id == user.id)).all()
    return {"items": [{"id": uid, "name": name} for uid, name in rows]}


@router.post("/blocks/{target_id}", status_code=204)
def block(target_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    chat.set_block(db, user, target_id, True)
    return Response(status_code=204)


@router.delete("/blocks/{target_id}", status_code=204)
def unblock(target_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    chat.set_block(db, user, target_id, False)
    return Response(status_code=204)


# ---------------------------------------------------------------- WebSocket
def _ws_user(ws: WebSocket) -> tuple[str, str] | None:
    auth = ws.headers.get("authorization", "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ws.cookies.get("access_token")
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        db = SessionLocal()
        try:
            user = db.get(User, uuid.UUID(payload["sub"]))
            if not user or user.is_blocked or payload.get("tv") != user.token_version:
                return None
            return str(user.id), user.profile.name
        finally:
            db.close()
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def _room_exists(room_id: str) -> bool:
    db = SessionLocal()
    try:
        room = db.get(ChatRoom, uuid.UUID(room_id))
        return bool(room and not room.deleted_at)
    except ValueError:
        return False
    finally:
        db.close()


async def _presence(room_id: str) -> None:
    ids = await run_in_threadpool(hub.online_users, room_id)
    await run_in_threadpool(hub.publish, {"type": "presence", "room_id": room_id, "online_count": len(ids),
                                          "online_ids": sorted(ids)[:200]})


async def _sender(ws: WebSocket, conn: Connection) -> None:
    while True:
        event = await conn.queue.get()
        if ws.application_state != WebSocketState.CONNECTED:
            return
        await ws.send_text(json.dumps(event, default=str))


@router.websocket("/ws")
async def websocket(ws: WebSocket):
    origin = ws.headers.get("origin")
    if origin and origin not in get_settings().cors_origins:  # bloqueia cross-site WebSocket hijacking
        await ws.close(code=4403)
        return
    ident = await run_in_threadpool(_ws_user, ws)
    if not ident:
        await ws.close(code=4401)
        return
    user_id, user_name = ident
    await ws.accept()
    conn = Connection(user_id=user_id, loop=asyncio.get_running_loop(), queue=asyncio.Queue(maxsize=1000))
    hub.register(conn)
    sender = asyncio.create_task(_sender(ws, conn))
    conn.queue.put_nowait({"type": "ready", "user_id": user_id})
    last_typing = 0.0
    try:
        while True:
            raw = await ws.receive_text()
            if len(raw) > 2000:
                continue
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            kind, room_id = data.get("type"), str(data.get("room_id") or "")
            if kind == "subscribe" and room_id:
                if len(conn.rooms) >= 20 or not await run_in_threadpool(_room_exists, room_id):
                    conn.queue.put_nowait({"type": "error", "detail": "Sala indisponível", "room_id": room_id})
                    continue
                await run_in_threadpool(hub.join, conn, room_id)
                conn.queue.put_nowait({"type": "subscribed", "room_id": room_id})
                await _presence(room_id)
            elif kind == "unsubscribe" and room_id in conn.rooms:
                await run_in_threadpool(hub.leave, conn, room_id)
                await _presence(room_id)
            elif kind == "ping":
                await run_in_threadpool(hub.heartbeat, conn)
                conn.queue.put_nowait({"type": "pong", "t": data.get("t")})
            elif kind == "typing" and room_id in conn.rooms and time.time() - last_typing > 2:
                last_typing = time.time()
                await run_in_threadpool(hub.publish, {"type": "typing", "room_id": room_id,
                                                      "user": {"id": user_id, "name": user_name}})
    except WebSocketDisconnect:
        pass
    finally:
        left = hub.unregister(conn)
        sender.cancel()
        for room_id in left:
            await _presence(room_id)
