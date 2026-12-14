"""Fila de Publicação do Estúdio YouTube. Nenhum envio acontece sem POST /{id}/confirm do próprio usuário."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import current_user, require_tool
from app.models import User, YoutubePublication
from app.services import youtube as yt
from app.services import youtube_publish as pubs

router = APIRouter(prefix="/youtube/publications", tags=["youtube-publications"])

QUEUE = ("draft", "in_review", "awaiting_approval", "approved", "scheduled", "preparing", "uploading", "failed")


class CreateIn(BaseModel):
    project_id: uuid.UUID


class ConfirmIn(BaseModel):
    fingerprint: str = Field(min_length=64, max_length=64)
    when: Literal["now", "schedule"]


class AuthorizeIn(BaseModel):
    channel_id: uuid.UUID | None = None


@router.get("")
def list_publications(view: Literal["queue", "history", "all"] = "queue", status: str | None = None,
                      user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(YoutubePublication).where(YoutubePublication.user_id == user.id)
    if status:
        q = q.where(YoutubePublication.status == status)
    elif view == "queue":
        q = q.where(YoutubePublication.status.in_(QUEUE))
    elif view == "history":
        q = q.where(YoutubePublication.status.in_(pubs.HISTORY))
    rows = db.scalars(q.order_by(YoutubePublication.updated_at.desc()).limit(200))
    return {"items": [pubs.serialize(db, p) for p in rows], "quota": pubs.quota_status(db),
            "google": yt.status(), "categories": pubs.CATEGORIES}


@router.post("", status_code=201)
def create_publication(body: CreateIn, user: User = Depends(require_tool("youtube_pro")), db: Session = Depends(get_db)):
    pub = pubs.create_from_production(db, user, body.project_id)
    db.commit()
    return pubs.serialize(db, pub)


@router.post("/authorize-upload")
def authorize_upload(body: AuthorizeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Autorização incremental do escopo youtube.upload (página oficial do Google; nunca pedimos senha)."""
    if body.channel_id:
        yt.get_owned(db, user.id, body.channel_id)
    if not ratelimit.hit(f"ytconnect:{user.id}", 10, 600):
        raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos.")
    url, verifier = yt.start_connect(user.id, upload=True, ret="publicacoes")
    s = get_settings()
    r = JSONResponse({"authorization_url": url})
    r.set_cookie(yt.VERIFIER_COOKIE, verifier, max_age=int(yt.STATE_TTL.total_seconds()), httponly=True,
                 secure=s.COOKIE_SECURE, samesite="lax", domain=s.COOKIE_DOMAIN, path="/api/v1/youtube/oauth")
    return r


@router.get("/{pub_id}")
def get_publication(pub_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return pubs.serialize(db, pubs.get_owned(db, user.id, pub_id))


@router.patch("/{pub_id}")
def update_publication(pub_id: uuid.UUID, body: pubs.PublicationPatch, user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    pub = pubs.update(db, user, pubs.get_owned(db, user.id, pub_id), body)
    db.commit()
    return pubs.serialize(db, pub)


@router.delete("/{pub_id}", status_code=204)
def delete_publication(pub_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    pubs.delete(db, pubs.get_owned(db, user.id, pub_id))
    db.commit()


@router.post("/{pub_id}/review")
def review_publication(pub_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    pub = pubs.review(db, pubs.get_owned(db, user.id, pub_id))
    db.commit()
    return pubs.serialize(db, pub)


@router.post("/{pub_id}/confirm")
def confirm_publication(pub_id: uuid.UUID, body: ConfirmIn, user: User = Depends(require_tool("youtube_pro")), db: Session = Depends(get_db)):
    if not ratelimit.hit(f"ytpublish:{user.id}", 20, 3600):
        raise HTTPException(429, "Muitas publicações em pouco tempo. Aguarde um pouco.")
    pub = pubs.get_owned(db, user.id, pub_id)
    try:
        pubs.confirm(db, user, pub, body.fingerprint, body.when)
    except Exception:
        db.commit()  # persiste o status "in_review" com as pendências encontradas
        raise
    db.commit()
    if pub.status == "preparing":
        pubs.enqueue(pub.id)
        db.refresh(pub)
    return pubs.serialize(db, pub)


@router.post("/{pub_id}/cancel")
def cancel_publication(pub_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    pub = pubs.cancel(db, pubs.get_owned(db, user.id, pub_id))
    db.commit()
    return pubs.serialize(db, pub)


@router.post("/{pub_id}/retry")
def retry_publication(pub_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not ratelimit.hit(f"ytpublish:{user.id}", 20, 3600):  # cada novo envio consome cota compartilhada da API do YouTube
        raise HTTPException(429, "Muitas tentativas de envio em pouco tempo. Aguarde um pouco.")
    pub = pubs.retry(db, pubs.get_owned(db, user.id, pub_id))
    db.commit()
    if pub.status == "preparing":
        pubs.enqueue(pub.id)
        db.refresh(pub)
    return pubs.serialize(db, pub)


@router.get("/{pub_id}/history")
def publication_history(pub_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"items": pubs.history(db, pubs.get_owned(db, user.id, pub_id))}
