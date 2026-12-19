"""Rotas do usuário: créditos, pagamentos, projetos, jobs, arquivos, personagens, notificações, sistema."""
import time
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import current_user, idempotency_key, require_tool
from app.core.ratelimit import limiter
from app.core.security import sign
from app.models import (
    CommunityPost,
    CreditReservation,
    CreditTransaction,
    GenerationJob,
    Notification,
    Payment,
    User,
    VideoAsset,
    VideoCharacter,
    VideoProject,
    VideoScene,
    YoutubeChannel,
    YoutubePublication,
    utcnow,
)
from app.providers import registry
from app.providers.storage import LocalStorage
from app.schemas import (
    ChangePlanIn,
    UpgradeIn,
    FactoryQuoteIn,
    AssetOut,
    CharacterIn,
    CharacterOut,
    CheckoutIn,
    JobOut,
    NotificationOut,
    NotificationPrefsIn,
    PlanOut,
    SubscribeIn,
    PackageOut,
    PaymentOut,
    PricingOut,
    ProjectCreateIn,
    ProjectDetailOut,
    ProjectOut,
    ProjectUpdateIn,
    SceneOut,
    TransactionOut,
    WalletOut,
)
from app.services import characters, cost_engine, credit_alerts, credits, entitlements, library, payments, pricing, subscriptions
from app.services import notifications as notif
from app.services.community import profile_stats

router = APIRouter()


# ---------- Sistema ----------
@router.get("/health", tags=["system"])
def health():
    return {"status": "ok"}


@router.get("/system/config", tags=["system"])
def system_config():
    s = get_settings()
    return {"brand_name": s.BRAND_NAME, "ai_provider_mode": s.AI_PROVIDER_MODE, "payment_provider": s.PAYMENT_PROVIDER,
            "providers": registry.status()}


# ---------- Créditos ----------
@router.get("/credits/wallet", response_model=WalletOut, tags=["credits"])
def wallet(user: User = Depends(current_user), db: Session = Depends(get_db)):
    credits.get_wallet(db, user.id)
    subscriptions.grant_due(db, user.id)   # libera ciclos vencidos do plano anual (idempotente)
    credits.expire_lots(db, user.id)        # aplica validades vencidas
    sub = subscriptions.current(db, user)
    credit_alerts.check(db, user.id)        # alerta de saldo baixo, no máximo 1x por nível e ciclo
    db.commit()
    w = credits.get_wallet(db, user.id)
    return WalletOut(balance=w.balance, reserved=w.reserved, breakdown=credits.breakdown(db, user.id),
                     next_grant=subscriptions.next_grant(db, sub), usage=credit_alerts.usage(db, user.id))


TOOL_JOB_PREFIX = {"clipes": "clips_", "video_3d": "story_", "youtube": "yt_"}


def _tool_of(job_type: str | None) -> str | None:
    return next((t for t, pre in TOOL_JOB_PREFIX.items() if job_type and job_type.startswith(pre)), None)


@router.get("/credits/transactions", tags=["credits"])
def transactions(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                 kind: str | None = Query(None, pattern="^(entradas|consumo|estornos)$"),
                 tool: str | None = Query(None, pattern="^(clipes|video_3d|youtube)$"),
                 user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = (select(CreditTransaction, GenerationJob.type).outerjoin(GenerationJob, GenerationJob.id == CreditTransaction.job_id)
         .where(CreditTransaction.user_id == user.id))
    if kind == "entradas":
        q = q.where(CreditTransaction.type.in_(("purchase", "admin_adjust", "subscription", "welcome")), CreditTransaction.amount > 0)
    elif kind == "consumo":
        q = q.where(CreditTransaction.type.in_(("reserve", "capture", "expire")))
    elif kind == "estornos":
        q = q.where(CreditTransaction.type.in_(("release", "refund", "chargeback")))
    if tool:
        q = q.where(GenerationJob.type.like(f"{TOOL_JOB_PREFIX[tool]}%"))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.execute(q.order_by(CreditTransaction.created_at.desc(), CreditTransaction.id.desc()).limit(limit).offset(offset)).all()
    return {"items": [TransactionOut.model_validate(t).model_copy(update={"tool": _tool_of(jt)}) for t, jt in rows], "total": total}


# ---------- Assinatura ----------
@router.get("/subscriptions/plans", response_model=list[PlanOut], tags=["subscriptions"])
def list_plans():
    return pricing.plans()


@router.get("/subscriptions/free-plan", tags=["subscriptions"])
def free_plan():
    return pricing.free_plan()


@router.get("/subscriptions/me", tags=["subscriptions"])
def my_subscription(user: User = Depends(current_user), db: Session = Depends(get_db)):
    sub = subscriptions.current(db, user)
    if sub:
        sub = subscriptions.refresh(db, sub)
    db.commit()
    return {"subscription": subscriptions.serialize(sub, db), "addon_requires_subscription": bool(pricing.value("ADDON_REQUIRES_SUBSCRIPTION"))}


@router.post("/subscriptions", status_code=201, tags=["subscriptions"], dependencies=[Depends(limiter("checkout"))])
def subscribe(data: SubscribeIn, user: User = Depends(current_user), key: str = Depends(idempotency_key),
              db: Session = Depends(get_db)):
    try:
        sub = subscriptions.start(db, user, data.plan_id, data.billing_cycle, data.method, data.cpf_cnpj, idem_key=key)
    except pricing.PricingError as e:
        raise HTTPException(400, str(e)) from None
    return {"subscription": subscriptions.serialize(sub, db)}


@router.post("/subscriptions/change-plan", tags=["subscriptions"], dependencies=[Depends(limiter("checkout"))])
def change_plan(data: ChangePlanIn, user: User = Depends(current_user), key: str = Depends(idempotency_key),
                db: Session = Depends(get_db)):
    try:
        sub = subscriptions.change_plan(db, user, data.plan_id, idem_key=key)
    except pricing.PricingError as e:
        raise HTTPException(400, str(e)) from None
    return {"subscription": subscriptions.serialize(sub, db)}


@router.get("/subscriptions/upgrade-quote", tags=["subscriptions"])
def upgrade_quote(plan_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        q = subscriptions.upgrade_quote(db, user, plan_id[:32])
    except pricing.PricingError as e:
        raise HTTPException(400, str(e)) from None
    db.commit()
    return q


@router.post("/subscriptions/upgrade", status_code=201, tags=["subscriptions"], dependencies=[Depends(limiter("checkout"))])
def upgrade(data: UpgradeIn, user: User = Depends(current_user), key: str = Depends(idempotency_key),
            db: Session = Depends(get_db)):
    """Cria a cobrança da diferença proporcional. O plano só muda após a confirmação do pagamento pelo provedor.
    Idempotency-Key: a mesma chave devolve a mesma operação (nunca uma segunda cobrança)."""
    try:
        subscriptions.start_upgrade(db, user, data.plan_id, data.method, data.cpf_cnpj, idem_key=key)
    except pricing.PricingError as e:
        raise HTTPException(400, str(e)) from None
    sub = subscriptions.current(db, user)
    return {"subscription": subscriptions.serialize(sub, db)}


@router.get("/access", tags=["subscriptions"])
def my_access(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Ferramentas liberadas e estado de pagamento (o backend verifica de novo em cada operação)."""
    out = entitlements.serialize(db, user)
    db.commit()
    return out


@router.post("/subscriptions/cancel", tags=["subscriptions"])
def cancel_subscription(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"subscription": subscriptions.serialize(subscriptions.cancel(db, user), db)}


@router.post("/subscriptions/mock-charge", tags=["subscriptions"])
def mock_subscription_charge(user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = get_settings()
    if s.ENV == "production":
        raise HTTPException(404, "Indisponível")
    if s.PAYMENT_PROVIDER == "asaas" and s.ASAAS_ENV == "sandbox":
        return {"subscription": subscriptions.serialize(subscriptions.sandbox_charge(db, user), db)}
    if s.PAYMENT_PROVIDER != "mock":
        raise HTTPException(404, "Indisponível")
    return {"subscription": subscriptions.serialize(subscriptions.mock_charge(db, user), db)}


@router.get("/credits/packages", response_model=list[PackageOut], tags=["credits"])
def list_packages():
    return pricing.packages()


@router.get("/credits/pricing", response_model=PricingOut, tags=["credits"])
def get_pricing():
    return pricing.pricing_table()


@router.post("/credits/factory-quote", tags=["credits"])
def factory_quote(data: FactoryQuoteIn, user: User = Depends(current_user)):
    """Orçamento consolidado (somente cálculo; nada é cobrado nem gerado)."""
    try:
        return cost_engine.factory_quote([s.model_dump() for s in data.steps])
    except pricing.PricingError as e:
        raise HTTPException(422, str(e)) from None


# ---------- Pagamentos ----------
@router.post("/payments/checkout", response_model=PaymentOut, status_code=201, tags=["payments"],
             dependencies=[Depends(limiter("checkout"))])
def checkout(data: CheckoutIn, user: User = Depends(current_user), key: str = Depends(idempotency_key), db: Session = Depends(get_db)):
    try:
        return payments.create_checkout(db, user, data.package_id, data.method, key, data.cpf_cnpj)
    except pricing.PricingError as e:
        raise HTTPException(400, str(e)) from None


@router.get("/payments/billing-profile", tags=["payments"])
def billing_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Formas de pagamento disponíveis e se o CPF/CNPJ ainda precisa ser informado (nunca devolve o documento)."""
    return payments.billing_profile(db, user)


@router.get("/payments", response_model=list[PaymentOut], tags=["payments"])
def my_payments(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return list(db.scalars(select(Payment).where(Payment.user_id == user.id).order_by(Payment.created_at.desc()).limit(100)))


@router.get("/payments/{payment_id}", response_model=PaymentOut, tags=["payments"])
def get_payment(payment_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(Payment, payment_id)
    if not p or p.user_id != user.id:
        raise HTTPException(404, "Pagamento não encontrado")
    if p.provider != "mock":
        p = payments.refresh_from_provider(db, p)
    return p


@router.post("/payments/{payment_id}/mock-approve", response_model=PaymentOut, tags=["payments"])
def mock_approve(payment_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = get_settings()
    if s.ENV == "production":
        raise HTTPException(404, "Indisponível")
    if s.PAYMENT_PROVIDER == "asaas" and s.ASAAS_ENV == "sandbox":
        return payments.sandbox_confirm(db, user, payment_id)  # simulação oficial do Sandbox do Asaas
    if s.PAYMENT_PROVIDER != "mock":
        raise HTTPException(404, "Indisponível")
    return payments.mock_approve(db, user, payment_id)


@router.post("/payments/webhook/mercadopago", tags=["payments"], dependencies=[Depends(limiter("webhook"))])
async def mp_webhook(request: Request, db: Session = Depends(get_db)):
    try:
        body = await request.json()
    except Exception:
        body = {}
    result = payments.handle_webhook(db, dict(request.headers), dict(request.query_params), body if isinstance(body, dict) else {})
    if result == "invalid_signature":
        raise HTTPException(401, "Assinatura inválida")
    return {"status": result}


@router.post("/payments/webhook/asaas", tags=["payments"], dependencies=[Depends(limiter("webhook"))])
async def asaas_webhook(request: Request, db: Session = Depends(get_db)):
    """Notificações do Asaas. Somente HTTP 200 é sucesso para o Asaas; token inválido → 401 (nada é processado).
    Falha temporária (rede/Asaas indisponível, cobrança conhecida ainda não consultável) → 503 para o Asaas reenviar.
    Regras de cada resultado: app/services/payments.py (handle_asaas_webhook)."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    try:
        result = payments.handle_asaas_webhook(db, dict(request.headers), body if isinstance(body, dict) else {})
    except payments.WebhookRetry:
        raise HTTPException(503, "Falha temporária ao confirmar o evento. Tente novamente.") from None
    if result == "invalid_signature":
        raise HTTPException(401, "Token inválido")
    return {"status": result}


# ---------- Projetos ----------
def owned_project(db: Session, user: User, project_id: uuid.UUID, type_: str | None = None) -> VideoProject:
    p = db.get(VideoProject, project_id)
    if not p or p.user_id != user.id or p.deleted_at or (type_ and p.type != type_):
        raise HTTPException(404, "Projeto não encontrado")
    return p


def project_detail(db: Session, p: VideoProject) -> ProjectDetailOut:
    db.refresh(p)
    assets = db.scalars(select(VideoAsset).where(VideoAsset.project_id == p.id).order_by(VideoAsset.created_at.desc()).limit(200))
    jobs = db.scalars(select(GenerationJob).where(GenerationJob.project_id == p.id).order_by(GenerationJob.created_at.desc()).limit(20))
    base = ProjectOut.model_validate(p).model_dump()
    return ProjectDetailOut(**base, scenes=[SceneOut.model_validate(s) for s in p.scenes],
                            assets=[AssetOut.model_validate(a) for a in assets
                                    if a.kind not in ("transcript", "anim_cache", "anim_cache_img")],
                            jobs=[JobOut.model_validate(j) for j in jobs])


PROJECT_STATUS_GROUPS = {
    "processing": ("processing", "generating"),
    "completed": ("ready", "completed"),
    "failed": ("failed",),
    "draft": ("draft", "uploaded", "script_ready"),
}


@router.get("/users/me/stats", tags=["users"])
def my_stats(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Métricas reais do usuário para o dashboard."""
    alive = (VideoProject.user_id == user.id, VideoProject.deleted_at.is_(None))
    by_type = dict(db.execute(select(VideoProject.type, func.count()).where(*alive).group_by(VideoProject.type)).all())
    processed = db.scalar(select(func.count()).select_from(VideoProject).where(
        *alive, VideoProject.status.in_(PROJECT_STATUS_GROUPS["completed"]))) or 0
    # Vídeos 3D criados: projetos com geração concluída com sucesso (edições posteriores não contam de novo).
    stories_done = db.scalar(select(func.count(func.distinct(GenerationJob.project_id))).join(
        VideoProject, GenerationJob.project_id == VideoProject.id).where(
        *alive, VideoProject.type == "stories", GenerationJob.type == "story_generate", GenerationJob.status == "succeeded")) or 0
    # Clipes gerados: cortes com vídeo renderizado (importações e processamentos falhos não contam).
    clips = db.scalar(select(func.count()).select_from(VideoScene).join(VideoProject, VideoScene.project_id == VideoProject.id)
                      .where(*alive, VideoScene.kind == "clip", VideoScene.output_asset_id.is_not(None))) or 0
    seconds = db.scalar(select(func.coalesce(func.sum(VideoAsset.duration_seconds), 0)).where(
        VideoAsset.user_id == user.id, VideoAsset.kind == "source")) or 0
    since = utcnow() - timedelta(days=30)
    consumed = db.scalar(select(func.coalesce(func.sum(CreditReservation.amount), 0)).where(
        CreditReservation.user_id == user.id, CreditReservation.status == "confirmed",
        CreditReservation.created_at >= since)) or 0
    yt_done = db.scalar(select(func.count(func.distinct(GenerationJob.project_id))).join(
        VideoProject, GenerationJob.project_id == VideoProject.id).where(
        *alive, VideoProject.type == "youtube", GenerationJob.type.in_(("yt_produce", "yt_auto")), GenerationJob.status == "succeeded")) or 0
    pubs = dict(db.execute(select(YoutubePublication.status, func.count()).where(YoutubePublication.user_id == user.id)
                           .group_by(YoutubePublication.status)).all())
    channels = db.scalar(select(func.count()).select_from(YoutubeChannel).where(YoutubeChannel.user_id == user.id,
                                                                                  YoutubeChannel.status == "active")) or 0
    return {
        "youtube_projects": by_type.get("youtube", 0),
        "youtube_videos_completed": yt_done,
        "youtube_published": pubs.get("published", 0),
        "youtube_scheduled": pubs.get("scheduled", 0),
        "youtube_channels": channels,
        "clips_projects": by_type.get("clips", 0),
        "stories_projects": by_type.get("stories", 0),
        "videos_processed": processed,
        "clips_generated": clips,
        "stories_completed": stories_done,
        "minutes_processed": round(float(seconds) / 60, 1),
        "credits_consumed_30d": int(consumed),
        **{k: v for k, v in profile_stats(db, user.id).items() if k in ("followers", "views_received", "likes_received")},
    }


@router.get("/projects", tags=["projects"])
def list_projects(type: str | None = Query(None, pattern="^(clips|stories|youtube)$"),
                  status: str | None = Query(None, pattern="^(processing|completed|failed|draft)$"),
                  published: bool | None = None,
                  youtube: str | None = Query(None, pattern="^(published|scheduled|unpublished)$"),
                  has_script: bool | None = None,
                  limit: int = Query(24, ge=1, le=100),
                  offset: int = Query(0, ge=0), user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(VideoProject).where(VideoProject.user_id == user.id, VideoProject.deleted_at.is_(None))
    if type:
        q = q.where(VideoProject.type == type)
    if status:
        q = q.where(VideoProject.status.in_(PROJECT_STATUS_GROUPS[status]))
    if published is not None:
        pub = select(CommunityPost.project_id).where(CommunityPost.user_id == user.id, CommunityPost.status == "active")
        q = q.where(VideoProject.id.in_(pub) if published else VideoProject.id.not_in(pub))
    if youtube:
        q = q.where(library.youtube_filter(user.id, youtube))
    if has_script:
        q = q.where(VideoProject.script.is_not(None))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    items = list(db.scalars(q.order_by(VideoProject.updated_at.desc()).limit(limit).offset(offset)))
    extra = library.enrich(db, user.id, items)
    return {"items": [{**ProjectOut.model_validate(p).model_dump(mode="json"), **extra.get(p.id, {})} for p in items], "total": total}


@router.get("/library/assets", tags=["projects"])
def library_assets(category: str = Query(..., pattern="^(" + "|".join(library.ASSET_CATEGORIES) + ")$"),
                   limit: int = Query(24, ge=1, le=100), offset: int = Query(0, ge=0),
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Arquivos do usuário por categoria (vídeos do YouTube, thumbnails, narrações, cenas, vídeos 3D, clipes)."""
    return library.list_assets(db, user.id, category, limit, offset)


@router.post("/projects", response_model=ProjectOut, status_code=201, tags=["projects"])
def create_project(data: ProjectCreateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = VideoProject(user_id=user.id, type=data.type, title=data.title.strip(), status="draft", settings={})
    db.add(p)
    db.commit()
    return p


@router.get("/projects/{project_id}", response_model=ProjectDetailOut, tags=["projects"])
def get_project(project_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return project_detail(db, owned_project(db, user, project_id))


@router.patch("/projects/{project_id}", response_model=ProjectOut, tags=["projects"])
def rename_project(project_id: uuid.UUID, data: ProjectUpdateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = owned_project(db, user, project_id)
    p.title = data.title.strip()
    db.commit()
    return p


@router.delete("/projects/{project_id}", status_code=204, tags=["projects"])
def delete_project(project_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = owned_project(db, user, project_id)
    if db.scalar(select(GenerationJob.id).where(GenerationJob.project_id == p.id, GenerationJob.status.in_(("queued", "running")))):
        raise HTTPException(409, "Aguarde o término das gerações em andamento")
    p.deleted_at = utcnow()
    db.commit()
    return Response(status_code=204)


@router.get("/jobs", tags=["projects"])
def list_jobs(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    q = select(GenerationJob).where(GenerationJob.user_id == user.id)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    items = db.scalars(q.order_by(GenerationJob.created_at.desc()).limit(limit).offset(offset))
    return {"items": [JobOut.model_validate(j) for j in items], "total": total}


@router.get("/jobs/{job_id}", response_model=JobOut, tags=["projects"])
def get_job(job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = db.get(GenerationJob, job_id)
    if not j or j.user_id != user.id:
        raise HTTPException(404, "Job não encontrado")
    return j


# ---------- Arquivos (URLs assinadas) ----------
@router.get("/files/{asset_id}/url", tags=["files"])
def file_url(asset_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = db.get(VideoAsset, asset_id)
    if not a or a.user_id != user.id:
        raise HTTPException(404, "Arquivo não encontrado")
    ttl = get_settings().SIGNED_URL_TTL_SECONDS
    return {"url": registry.get_storage().signed_url(a.storage_key, ttl), "expires_in": ttl, "is_mock": a.is_mock,
            "content_type": a.content_type}


@router.get("/files/local", tags=["files"], include_in_schema=False)
def local_file(key: str, exp: int, sig: str):
    storage = registry.get_storage()
    if not isinstance(storage, LocalStorage):
        raise HTTPException(404)
    import hmac

    if exp < time.time() or not hmac.compare_digest(sign(f"{key}:{exp}"), sig):
        raise HTTPException(403, "Link expirado ou inválido")
    path = storage.path(key)
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path, filename=path.name)


# ---------- Personagens ----------
def _char(db, user, cid) -> VideoCharacter:
    c = db.get(VideoCharacter, cid)
    if not c or c.user_id != user.id:
        raise HTTPException(404, "Personagem não encontrado")
    return c


@router.get("/characters", response_model=list[CharacterOut], tags=["characters"])
def list_characters(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(VideoCharacter).where(VideoCharacter.user_id == user.id).order_by(VideoCharacter.name))
    return [characters.serialize(db, c) for c in rows]


@router.post("/characters", response_model=CharacterOut, status_code=201, tags=["characters"])
def create_character(data: CharacterIn, user: User = Depends(require_tool("characters")), db: Session = Depends(get_db)):
    if db.scalar(select(func.count()).select_from(VideoCharacter).where(VideoCharacter.user_id == user.id)) >= 100:
        raise HTTPException(400, "Limite de 100 personagens")
    c = VideoCharacter(user_id=user.id, **data.model_dump())
    db.add(c)
    db.commit()
    return characters.serialize(db, c)


@router.get("/characters/{cid}", response_model=CharacterOut, tags=["characters"])
def get_character(cid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return characters.serialize(db, _char(db, user, cid))


@router.patch("/characters/{cid}", response_model=CharacterOut, tags=["characters"])
def update_character(cid: uuid.UUID, data: CharacterIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _char(db, user, cid)
    for k, v in data.model_dump().items():
        setattr(c, k, v)
    db.commit()
    return characters.serialize(db, c)


@router.post("/characters/{cid}/reference", response_model=CharacterOut, tags=["characters"],
            dependencies=[Depends(limiter("upload"))])
def set_character_reference(cid: uuid.UUID, file: UploadFile = File(...), user: User = Depends(require_tool("characters")),
                            db: Session = Depends(get_db)):
    c = _char(db, user, cid)
    a, stale = characters.set_reference(db, c, file)
    characters.commit(db, stale=stale, created=[a.storage_key])
    return characters.serialize(db, c)


@router.delete("/characters/{cid}/reference", response_model=CharacterOut, tags=["characters"])
def delete_character_reference(cid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _char(db, user, cid)
    characters.commit(db, stale=characters.remove_reference(db, c))
    return characters.serialize(db, c)


@router.delete("/characters/{cid}", status_code=204, tags=["characters"])
def delete_character(cid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _char(db, user, cid)
    stale = characters.remove_reference(db, c)
    db.delete(c)
    characters.commit(db, stale=stale)
    return Response(status_code=204)


# ---------- Notificações ----------
@router.get("/notifications", tags=["notifications"])
def list_notifications(limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0),
                       unread_only: bool = False, category: str | None = None,
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    base = select(Notification).where(Notification.user_id == user.id)
    unread = db.scalar(select(func.count()).select_from(base.where(Notification.read_at.is_(None)).subquery()))
    if category:
        if category not in notif.CATEGORIES:
            raise HTTPException(422, "Categoria inválida")
        base = base.where(Notification.kind.in_(notif.CATEGORIES[category]["kinds"]))
    if unread_only:
        base = base.where(Notification.read_at.is_(None))
    items = db.scalars(base.order_by(Notification.created_at.desc(), Notification.id.desc()).offset(offset).limit(limit))
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    return {"items": [NotificationOut.model_validate(n) for n in items], "total": total, "unread": unread}


@router.get("/notifications/preferences", tags=["notifications"])
def get_notification_prefs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _prefs_payload(notif.get_prefs(db, user.id))


@router.patch("/notifications/preferences", tags=["notifications"])
def update_notification_prefs(payload: NotificationPrefsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    unknown = set(payload.prefs) - set(notif.CATEGORIES)
    if unknown:
        raise HTTPException(422, "Categoria inválida")
    return _prefs_payload(notif.set_prefs(db, user.id, payload.prefs))


def _prefs_payload(values: dict) -> dict:
    return {"categories": [{"key": c, "label": m["label"], "description": m["description"], "locked": m["locked"],
                            "enabled": values[c]} for c, m in notif.CATEGORIES.items()]}


@router.post("/notifications/read-all", status_code=204, tags=["notifications"])
def read_all(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None)).values(read_at=utcnow()))
    db.commit()
    return Response(status_code=204)


@router.post("/notifications/{nid}/read", status_code=204, tags=["notifications"])
def read_one(nid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(update(Notification).where(Notification.id == nid, Notification.user_id == user.id).values(read_at=utcnow()))
    db.commit()
    return Response(status_code=204)
