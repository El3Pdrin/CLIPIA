"""Analytics dos canais do Estúdio YouTube (somente dados do próprio usuário, vindos das APIs oficiais)."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import current_user
from app.models import User
from app.services import youtube as yt
from app.services import youtube_analytics as ya

router = APIRouter(prefix="/youtube/analytics", tags=["youtube-analytics"])


class SyncIn(BaseModel):
    channel_id: uuid.UUID


class AuthorizeIn(BaseModel):
    channel_id: uuid.UUID | None = None
    revenue: bool = False


@router.get("")
def report(channel_id: uuid.UUID | None = None, period: str = "28", start: date | None = None, end: date | None = None,
           user: User = Depends(current_user), db: Session = Depends(get_db)):
    return ya.channel_report(db, user, channel_id, period, start, end)


@router.get("/videos/{video_id}")
def video_detail(video_id: str, channel_id: uuid.UUID, period: str = "28", start: date | None = None, end: date | None = None,
                 user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not ratelimit.hit(f"ytanalytics:video:{user.id}", 60, 3600):
        raise HTTPException(429, "Muitas consultas em pouco tempo. Aguarde alguns minutos.")
    return ya.video_report(db, user, channel_id, video_id[:32], period, start, end)


@router.post("/sync")
def sync(body: SyncIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ch = yt.get_owned(db, user.id, body.channel_id)
    if not ratelimit.hit(f"ytanalytics:sync:{ch.id}", 1, 600):
        raise HTTPException(429, "Este canal foi sincronizado há pouco. Tente novamente em alguns minutos.")
    ya.sync_channel(db, ch)
    db.commit()
    return {"analytics_status": ch.analytics_status, "analytics_error": ch.analytics_error,
            "analytics_synced_at": ch.analytics_synced_at.isoformat() if ch.analytics_synced_at else None}


@router.post("/authorize")
def authorize(body: AuthorizeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Autorização incremental: yt-analytics.readonly e, só se o usuário pedir, yt-analytics-monetary.readonly."""
    if body.channel_id:
        yt.get_owned(db, user.id, body.channel_id)
    if not ratelimit.hit(f"ytconnect:{user.id}", 10, 600):
        raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos.")
    url, verifier = yt.start_connect(user.id, analytics=True, revenue=body.revenue, ret="analytics")
    s = get_settings()
    r = JSONResponse({"authorization_url": url})
    r.set_cookie(yt.VERIFIER_COOKIE, verifier, max_age=int(yt.STATE_TTL.total_seconds()), httponly=True,
                 secure=s.COOKIE_SECURE, samesite="lax", domain=s.COOKIE_DOMAIN, path="/api/v1/youtube/oauth")
    return r
