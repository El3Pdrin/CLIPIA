"""Estúdio YouTube: rotas. Todos os dados são do usuário autenticado (sem acesso cruzado) e reais."""
import uuid

import jwt
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import _token, current_user, idempotency_key
from app.core.ratelimit import limiter
from app.core.errors import DomainError
from app.core.security import decode_access_token
from app.models import (
    CreditReservation,
    GenerationJob,
    Notification,
    User,
    VideoProject,
    YoutubeChannel,
    YoutubeIdea,
    YoutubePublication,
    utcnow,
)
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas import JobOut, QuoteOut
from app.services import credits
from app.services import youtube as yt
from app.services import youtube_ideas as ideas
from app.services import youtube_styles as styles
from app.services import youtube_templates as tpl
from app.services.jobs import enqueue

router = APIRouter(prefix="/youtube", tags=["youtube"])

YT_JOB_PREFIX = "yt_"
PRODUCED = ("ready", "completed")
IN_PROGRESS_JOB = ("queued", "running")
AWAITING_PUB = ("in_review", "awaiting_approval", "approved", "scheduled")


def _iso(d):
    return d.isoformat() if d else None


@router.get("/overview")
def overview(user: User = Depends(current_user), db: Session = Depends(get_db)):
    uid = user.id
    n = lambda q: int(db.scalar(q) or 0)  # noqa: E731

    channels = db.execute(
        select(YoutubeChannel.status, YoutubeChannel.subscriber_count, YoutubeChannel.view_count,
               YoutubeChannel.hidden_subscriber_count, YoutubeChannel.last_synced_at)
        .where(YoutubeChannel.user_id == uid, YoutubeChannel.status != "disconnected")
    ).all()
    synced = [c for c in channels if c.last_synced_at is not None]
    # Métricas só existem para canais sincronizados com a API oficial; sem canal sincronizado, null (nunca 0 inventado).
    views = sum(c.view_count or 0 for c in synced) if synced else None
    subs_known = [c for c in synced if not c.hidden_subscriber_count and c.subscriber_count is not None]
    subs = sum(c.subscriber_count for c in subs_known) if subs_known else None

    yt_projects = select(VideoProject.id).where(VideoProject.user_id == uid, VideoProject.type == "youtube")
    jobs_running = n(select(func.count()).select_from(GenerationJob).where(
        GenerationJob.user_id == uid, GenerationJob.type.like(f"{YT_JOB_PREFIX}%"), GenerationJob.status.in_(IN_PROGRESS_JOB)))
    pub_count = lambda *st: n(select(func.count()).select_from(YoutubePublication).where(  # noqa: E731
        YoutubePublication.user_id == uid, YoutubePublication.status.in_(st)))
    credits_used = n(select(func.sum(CreditReservation.amount)).join(GenerationJob, GenerationJob.id == CreditReservation.job_id).where(
        CreditReservation.user_id == uid, CreditReservation.status == "confirmed", GenerationJob.type.like(f"{YT_JOB_PREFIX}%")))

    stats = {
        "channels_connected": sum(1 for c in channels if c.status == "active"),
        "channels_attention": sum(1 for c in channels if c.status != "active"),
        "videos_produced": n(select(func.count()).select_from(VideoProject).where(
            VideoProject.user_id == uid, VideoProject.type == "youtube", VideoProject.status.in_(PRODUCED))),
        "videos_published": pub_count("published"),
        "awaiting_publication": pub_count(*AWAITING_PUB),
        "productions_in_progress": jobs_running,
        "productions_failed": n(select(func.count()).select_from(VideoProject).where(
            VideoProject.user_id == uid, VideoProject.type == "youtube", VideoProject.status == "failed")) + pub_count("failed"),
        "total_views": views,
        "total_subscribers": subs,
        "credits_used": credits_used,
    }

    def pubs(where, order, limit=5):
        rows = db.scalars(select(YoutubePublication).where(YoutubePublication.user_id == uid, *where).order_by(order).limit(limit)).all()
        return [{"id": str(p.id), "title": p.title, "status": p.status, "visibility": p.visibility,
                 "scheduled_at": _iso(p.scheduled_at), "published_at": _iso(p.published_at),
                 "youtube_video_id": p.youtube_video_id} for p in rows]

    productions = db.scalars(select(VideoProject).where(VideoProject.id.in_(yt_projects))
                             .order_by(VideoProject.updated_at.desc()).limit(5)).all()
    ideas = db.scalars(select(YoutubeIdea).where(YoutubeIdea.user_id == uid, YoutubeIdea.deleted_at.is_(None),
                                                 YoutubeIdea.status == "saved")
                       .order_by(YoutubeIdea.is_favorite.desc(), YoutubeIdea.created_at.desc()).limit(5)).all()
    tasks = db.scalars(select(GenerationJob).where(GenerationJob.user_id == uid, GenerationJob.type.like(f"{YT_JOB_PREFIX}%"),
                                                   GenerationJob.status.in_(IN_PROGRESS_JOB))
                       .order_by(GenerationJob.created_at.desc()).limit(5)).all()
    notes = db.scalars(select(Notification).where(Notification.user_id == uid, Notification.read_at.is_(None),
                                                  Notification.link.like("/app/youtube%"))
                       .order_by(Notification.created_at.desc()).limit(5)).all()

    return {
        "stats": stats,
        "recent_productions": [{"id": str(p.id), "title": p.title, "status": p.status, "updated_at": _iso(p.updated_at)}
                               for p in productions],
        "recent_publications": pubs([YoutubePublication.status == "published"], YoutubePublication.published_at.desc()),
        "upcoming_schedules": pubs([YoutubePublication.status == "scheduled", YoutubePublication.scheduled_at >= utcnow()],
                                   YoutubePublication.scheduled_at.asc()),
        "saved_ideas": [{"id": str(i.id), "title": i.title, "niche": i.niche, "is_favorite": i.is_favorite,
                         "created_at": _iso(i.created_at)} for i in ideas],
        "tasks_in_progress": [{"id": str(j.id), "type": j.type, "status": j.status, "progress": j.progress,
                               "stage": j.stage, "created_at": _iso(j.created_at)} for j in tasks],
        "notifications": [{"id": str(x.id), "title": x.title, "body": x.body, "link": x.link,
                           "created_at": _iso(x.created_at)} for x in notes],
    }


# ---------- Meus Canais ----------
def _owned_channels(db: Session, uid):
    return db.scalars(select(YoutubeChannel).where(YoutubeChannel.user_id == uid, YoutubeChannel.status != "disconnected")
                      .order_by(YoutubeChannel.is_default.desc(), YoutubeChannel.created_at)).all()


@router.get("/channels")
def list_channels(user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = yt.status()
    return {"available": st["available"], "reason": st["reason"], "message": st["message"],
            "max_channels": yt.MAX_CHANNELS, "scopes": yt.SCOPES,
            "items": [yt.serialize(c) for c in _owned_channels(db, user.id)]}


@router.post("/channels/connect")
def connect_channel(user: User = Depends(current_user)):
    if not ratelimit.hit(f"ytconnect:{user.id}", 10, 600):
        raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos.")
    url, verifier = yt.start_connect(user.id)
    s = get_settings()
    r = JSONResponse({"authorization_url": url})
    r.set_cookie(yt.VERIFIER_COOKIE, verifier, max_age=int(yt.STATE_TTL.total_seconds()), httponly=True,
                 secure=s.COOKIE_SECURE, samesite="lax", domain=s.COOKIE_DOMAIN, path="/api/v1/youtube/oauth")
    return r


def _back(result: str, code: str | None = None, path: str = "/app/youtube/canais") -> RedirectResponse:
    s = get_settings()
    q = f"conectado={result}" if code is None else f"erro={code}"
    r = RedirectResponse(f"{s.FRONTEND_URL.rstrip('/')}{path}?{q}", status_code=303)
    r.delete_cookie(yt.VERIFIER_COOKIE, domain=s.COOKIE_DOMAIN, path="/api/v1/youtube/oauth")
    return r


@router.get("/oauth/callback", include_in_schema=False)
def oauth_callback(request: Request, db: Session = Depends(get_db), code: str | None = None,
                   state: str | None = None, error: str | None = None):
    """Retorno do Google. Erros voltam ao frontend como ?erro=<código>, sem detalhes técnicos."""
    path = yt.state_return(state)
    token = _token(request)
    try:
        payload = decode_access_token(token) if token else None
        user = db.get(User, uuid.UUID(payload["sub"])) if payload else None
    except (jwt.PyJWTError, KeyError, ValueError):
        user = None
    if user is None or user.is_blocked or payload.get("tv") != user.token_version:
        return _back("", "sessao", path)
    if error:
        return _back("", "negado" if error == "access_denied" else "google", path)
    if not code or not state:
        return _back("", "estado", path)
    try:
        yt.verify_state(state, request.cookies.get(yt.VERIFIER_COOKIE), user.id)
        chans = yt.complete_connect(db, user.id, code, request.cookies.get(yt.VERIFIER_COOKIE))
        db.commit()
    except DomainError as e:
        db.rollback()
        return _back("", e.code if e.code in ("estado", "negado", "escopo", "google", "sem_canal", "limite") else "google", path)
    return _back(str(len(chans)), path=path)


@router.post("/channels/{channel_id}/sync")
def sync_channel(channel_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ch = yt.get_owned(db, user.id, channel_id)
    if not ratelimit.hit(f"ytsync:{ch.id}", 1, 60):
        raise HTTPException(429, "Este canal acabou de ser sincronizado. Aguarde um minuto.")
    yt.sync_channel(db, ch)
    db.commit()
    return yt.serialize(ch)


@router.post("/channels/{channel_id}/default")
def set_default_channel(channel_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ch = yt.set_default(db, user.id, channel_id)
    db.commit()
    return yt.serialize(ch)


@router.delete("/channels/{channel_id}", status_code=204)
def disconnect_channel(channel_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    yt.disconnect(db, user.id, channel_id)
    db.commit()


# ---------- Caçador de Ideias ----------
class SearchIn(BaseModel):
    query: str | None = Field(None, max_length=120)
    niche: str | None = Field(None, max_length=60)
    subniche: str | None = Field(None, max_length=60)
    keyword: str | None = Field(None, max_length=60)
    country: str | None = Field(None, pattern="^[A-Za-z]{2}$")
    language: str | None = Field(None, pattern="^[A-Za-z]{2}$")
    period: Literal["7d", "30d", "90d", "365d", "any"] = "any"
    duration: Literal["any", "short", "medium", "long"] = "any"
    min_views: int | None = Field(None, ge=0)
    max_views: int | None = Field(None, ge=0)
    min_subscribers: int | None = Field(None, ge=0)
    max_subscribers: int | None = Field(None, ge=0)
    sort: Literal["relevance", "views", "date", "relative", "small_first"] = "relevance"
    preset: Literal["high_performance", "small_channels", "large_channels", "short", "long"] | None = None
    page_token: str | None = Field(None, max_length=200)


class IdeaIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    topic: str | None = Field(None, max_length=300)
    niche: str | None = Field(None, max_length=80)
    notes: str | None = Field(None, max_length=5000)
    channel_id: uuid.UUID | None = None
    is_favorite: bool = False
    reference: dict | None = None


class IdeaPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=300)
    topic: str | None = Field(None, max_length=300)
    niche: str | None = Field(None, max_length=80)
    notes: str | None = Field(None, max_length=5000)
    status: Literal["saved", "in_production", "produced", "archived"] | None = None
    channel_id: uuid.UUID | None = None
    is_favorite: bool | None = None


@router.get("/ideas/config")
def ideas_config(user: User = Depends(current_user)):
    st = ideas.status()
    return {**st, "niches": ideas.NICHES, "analysis_cost": ideas.analysis_cost()}


@router.post("/ideas/search", dependencies=[Depends(limiter("ytsearch"))])
def ideas_search(body: SearchIn, user: User = Depends(current_user)):
    return ideas.search(user, body.model_dump())


@router.get("/ideas")
def list_ideas(status: str | None = None, favorite: bool | None = None,
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(YoutubeIdea).where(YoutubeIdea.user_id == user.id, YoutubeIdea.deleted_at.is_(None))
    if status in ("saved", "in_production", "produced", "archived"):
        q = q.where(YoutubeIdea.status == status)
    if favorite is not None:
        q = q.where(YoutubeIdea.is_favorite.is_(favorite))
    rows = db.scalars(q.order_by(YoutubeIdea.created_at.desc()).limit(300)).all()
    return {"items": [ideas.serialize_idea(i) for i in rows]}


@router.post("/ideas", status_code=201)
def create_idea(body: IdeaIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    idea = ideas.create_idea(db, user.id, body.model_dump())
    db.commit()
    return ideas.serialize_idea(idea)


@router.patch("/ideas/{idea_id}")
def update_idea(idea_id: uuid.UUID, body: IdeaPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    idea = ideas.update_idea(db, user.id, idea_id, body.model_dump(exclude_unset=True))
    db.commit()
    return ideas.serialize_idea(idea)


@router.delete("/ideas/{idea_id}", status_code=204)
def delete_idea(idea_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    idea = ideas.get_idea(db, user.id, idea_id)
    idea.deleted_at = utcnow()
    db.commit()


@router.get("/ideas/{idea_id}/analysis/quote", response_model=QuoteOut)
def analysis_quote(idea_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ideas.get_idea(db, user.id, idea_id)
    cost = ideas.analysis_cost()
    w = credits.get_wallet(db, user.id)
    return QuoteOut(credits=cost, breakdown=[{"item": "Análise de vídeo de referência", "credits": cost}],
                    balance=w.balance, sufficient=w.balance >= cost)


@router.post("/ideas/{idea_id}/analyze", response_model=JobOut, dependencies=[Depends(limiter("generate"))])
def analyze_idea(idea_id: uuid.UUID, user: User = Depends(current_user), key: str = Depends(idempotency_key),
                 db: Session = Depends(get_db)):
    idea = ideas.get_idea(db, user.id, idea_id)
    job, created = ideas.start_analysis(db, user, idea, key)
    if created:
        enqueue(job.id)
        db.refresh(job)
    return JobOut.model_validate(job)


# ---------- Moldes ----------
class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    settings: tpl.TemplateSettings = Field(default_factory=tpl.TemplateSettings)
    script_structure: list[tpl.ScriptStep] | None = Field(None, max_length=8)
    identity: tpl.Identity = Field(default_factory=tpl.Identity)
    channel_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)


class TemplatePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    settings: tpl.TemplateSettings | None = None
    script_structure: list[tpl.ScriptStep] | None = Field(None, max_length=8)
    identity: tpl.Identity | None = None
    channel_ids: list[uuid.UUID] | None = Field(None, max_length=10)


class TemplateChannelsIn(BaseModel):
    channel_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)


class TemplateDefaultIn(BaseModel):
    channel_id: uuid.UUID | None = None


@router.get("/templates/catalog")
def templates_catalog(user: User = Depends(current_user)):
    return {
        "editing_styles": [{"key": k, "label": v} for k, v in tpl.EDITING_STYLES.items()],
        "script_steps": [{"key": k, "label": v} for k, v in tpl.SCRIPT_STEPS.items()],
        "defaults": {"settings": tpl.TemplateSettings().model_dump(mode="json"), "script_structure": tpl.default_structure(),
                     "identity": tpl.Identity().model_dump(mode="json")},
        "max_templates": tpl.MAX_TEMPLATES,
    }


@router.get("/templates")
def list_templates(channel_id: uuid.UUID | None = Query(None), user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(tpl.YoutubeTemplate).where(tpl.YoutubeTemplate.user_id == user.id, tpl.YoutubeTemplate.deleted_at.is_(None))
    if channel_id is not None:
        q = q.where(tpl.YoutubeTemplate.id.in_(select(tpl.YoutubeTemplateChannel.template_id)
                                                .where(tpl.YoutubeTemplateChannel.channel_id == channel_id)))
    rows = db.scalars(q.order_by(tpl.YoutubeTemplate.is_default.desc(), tpl.YoutubeTemplate.updated_at.desc())).all()
    return {"items": [tpl.serialize(db, t) for t in rows]}


@router.post("/templates", status_code=201)
def create_template(body: TemplateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = tpl.create(db, user.id, body.name, body.settings, body.script_structure, body.identity, body.channel_ids)
    db.commit()
    return tpl.serialize(db, t)


@router.get("/templates/{template_id}")
def get_template(template_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return tpl.serialize(db, tpl.get_owned(db, user.id, template_id))


@router.patch("/templates/{template_id}")
def update_template(template_id: uuid.UUID, body: TemplatePatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = tpl.get_owned(db, user.id, template_id)
    data = {k: getattr(body, k) for k in body.model_fields_set}
    tpl.update_template(db, user.id, t, data)
    db.commit()
    return tpl.serialize(db, t)


@router.delete("/templates/{template_id}", status_code=204)
def delete_template(template_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tpl.delete(db, user.id, tpl.get_owned(db, user.id, template_id))
    db.commit()


@router.post("/templates/{template_id}/duplicate", status_code=201)
def duplicate_template(template_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    copy = tpl.duplicate(db, user.id, tpl.get_owned(db, user.id, template_id))
    db.commit()
    return tpl.serialize(db, copy)


@router.post("/templates/{template_id}/default")
def default_template(template_id: uuid.UUID, body: TemplateDefaultIn, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    t = tpl.get_owned(db, user.id, template_id)
    tpl.set_default(db, user.id, t, body.channel_id)
    db.commit()
    return tpl.serialize(db, t)


@router.put("/templates/{template_id}/channels")
def template_channels(template_id: uuid.UUID, body: TemplateChannelsIn, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    t = tpl.get_owned(db, user.id, template_id)
    tpl.set_channels(db, user.id, t, body.channel_ids)
    db.commit()
    return tpl.serialize(db, t)


@router.post("/templates/assets", status_code=201, dependencies=[Depends(limiter("upload"))])
def upload_template_asset(slot: Literal["logo", "watermark"] = Query(...), file: UploadFile = File(...),
                          user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = tpl.upload_brand_image(db, user.id, file, slot)
    db.commit()
    return {"asset_id": str(a.id), "url": tpl._asset_url(db, a.id), "width": a.width, "height": a.height}


# ---------- Estilos de edição ----------
class StylePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    description: str | None = Field(None, max_length=2000)
    config: styles.StyleConfig | None = None


class StyleApplyIn(BaseModel):
    template_id: uuid.UUID
    merge: bool = True


@router.get("/styles")
def list_styles(user: User = Depends(current_user), db: Session = Depends(get_db)):
    custom = db.scalars(select(styles.YoutubeStyle).where(styles.YoutubeStyle.user_id == user.id, styles.YoutubeStyle.deleted_at.is_(None))
                        .order_by(styles.YoutubeStyle.created_at.desc())).all()
    return {"builtin": styles.catalog(), "custom": [styles.serialize_custom(db, s) for s in custom],
            "analysis_cost": styles.analysis_cost(), "max_custom": styles.MAX_CUSTOM}


@router.post("/styles/custom", status_code=201, dependencies=[Depends(limiter("upload"))])
def create_custom_style(files: list[UploadFile] = File(...), name: str = Form("", max_length=120), notes: str = Form("", max_length=1000),
                        user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = styles.create_from_reference(db, user, files, name, notes)
    db.commit()
    return styles.serialize_custom(db, st)


@router.get("/styles/custom/{style_id}")
def get_custom_style(style_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return styles.serialize_custom(db, styles.get_custom(db, user.id, style_id))


@router.patch("/styles/custom/{style_id}")
def update_custom_style(style_id: uuid.UUID, body: StylePatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = styles.get_custom(db, user.id, style_id)
    if body.name is not None:
        st.name = body.name.strip()
    if body.description is not None:
        st.description = body.description.strip()
    if body.config is not None:
        if st.status != "ready":
            raise DomainError("Analise a referência antes de ajustar as configurações.", code="style_not_ready")
        st.config = body.config.model_dump(mode="json")
    db.commit()
    return styles.serialize_custom(db, st)


@router.delete("/styles/custom/{style_id}", status_code=204)
def delete_custom_style(style_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    styles.delete_custom(db, user.id, styles.get_custom(db, user.id, style_id))
    db.commit()


@router.get("/styles/custom/{style_id}/analysis/quote", response_model=QuoteOut)
def style_analysis_quote(style_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    styles.get_custom(db, user.id, style_id)
    cost = styles.analysis_cost()
    w = credits.get_wallet(db, user.id)
    return QuoteOut(credits=cost, breakdown=[{"item": "Análise de referência de estilo", "credits": cost}],
                    balance=w.balance, sufficient=w.balance >= cost)


@router.post("/styles/custom/{style_id}/analyze", response_model=JobOut, dependencies=[Depends(limiter("generate"))])
def analyze_custom_style(style_id: uuid.UUID, user: User = Depends(current_user), key: str = Depends(idempotency_key),
                         db: Session = Depends(get_db)):
    st = styles.get_custom(db, user.id, style_id)
    job, created = styles.start_analysis(db, user, st, key)
    if created:
        enqueue(job.id)
        db.refresh(job)
    return JobOut.model_validate(job)


@router.post("/styles/{style_key}/apply")
def apply_style(style_key: str, body: StyleApplyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = tpl.get_owned(db, user.id, body.template_id)
    styles.apply_to_template(db, user.id, style_key, t, body.merge)
    db.commit()
    return tpl.serialize(db, t)
