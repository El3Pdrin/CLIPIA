"""Área administrativa. Autorização no backend (role admin) e auditoria de toda ação."""
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import admin_user, idempotency_key
from app.core.errors import InsufficientCredits
from app.core.ratelimit import client_ip
from app.models import (
    AdminAuditLog,
    AppSetting,
    ChatMessage,
    CommunityComment,
    CommunityPost,
    Subscription,
    CreditReservation,
    CreditTransaction,
    CreditWallet,
    GenerationJob,
    Payment,
    ProviderConfig,
    User,
    UserProfile,
    utcnow,
)
from app.providers import registry
from app.schemas import (
    AnnouncementIn,
    ModerationResolveIn,
    PricingUpdateIn,
    AdminCreditAdjustIn,
    AdminProviderUpdateIn,
    AdminReasonIn,
    AuditOut,
    JobOut,
    PaymentOut,
    TransactionOut,
    UserOut,
)
from app.services import cost_engine, credits, moderation, pricing, subscriptions
from app.services.audit import audit
from app.services.notifications import broadcast, notify

router = APIRouter(prefix="/admin", tags=["admin"])


def _user_row(u: User, w: CreditWallet | None) -> dict:
    return {**UserOut.model_validate(u).model_dump(mode="json"), "balance": w.balance if w else 0,
            "reserved": w.reserved if w else 0, "last_login_at": u.last_login_at}


def _job_admin(j: GenerationJob) -> dict:
    return {**JobOut.model_validate(j).model_dump(mode="json"), "user_id": str(j.user_id), "logs": j.logs,
            "params": j.params, "provider_cost_cents": j.provider_cost_cents}


@router.get("/dashboard")
def dashboard(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=30)
    jobs_by_status = dict(db.execute(select(GenerationJob.status, func.count()).group_by(GenerationJob.status)).all())
    return {
        "users_total": db.scalar(select(func.count()).select_from(User)),
        "users_blocked": db.scalar(select(func.count()).select_from(User).where(User.is_blocked.is_(True))),
        "users_new_30d": db.scalar(select(func.count()).select_from(User).where(User.created_at >= since)),
        "revenue_cents_30d": db.scalar(select(func.coalesce(func.sum(Payment.amount_cents), 0)).where(
            Payment.status == "approved", Payment.is_test.is_(False), Payment.approved_at >= since)),
        "payments_pending": db.scalar(select(func.count()).select_from(Payment).where(Payment.status == "pending")),
        "jobs_by_status": jobs_by_status,
        "technical_failures_30d": db.scalar(select(func.count()).select_from(GenerationJob).where(
            GenerationJob.failure_kind == "technical", GenerationJob.created_at >= since)),
        "credits_in_circulation": db.scalar(select(func.coalesce(func.sum(CreditWallet.balance), 0))),
        "credits_reserved": db.scalar(select(func.coalesce(func.sum(CreditWallet.reserved), 0))),
        "provider_cost_cents_30d": db.scalar(select(func.coalesce(func.sum(GenerationJob.provider_cost_cents), 0)).where(
            GenerationJob.created_at >= since)),
        "providers": registry.status(),
    }


@router.get("/users")
def users(q: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
          admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    stmt = select(User, CreditWallet).join(UserProfile, UserProfile.user_id == User.id).outerjoin(CreditWallet, CreditWallet.user_id == User.id)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(func.lower(User.email).like(like), func.lower(UserProfile.name).like(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(User.created_at.desc()).limit(limit).offset(offset)).all()
    return {"items": [_user_row(u, w) for u, w in rows], "total": total}


def _get_user(db: Session, uid: uuid.UUID) -> User:
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "Usuário não encontrado")
    return u


@router.get("/users/{uid}")
def user_detail(uid: uuid.UUID, request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    u = _get_user(db, uid)
    w = credits.get_wallet(db, u.id)
    txs = db.scalars(select(CreditTransaction).where(CreditTransaction.user_id == u.id).order_by(CreditTransaction.created_at.desc()).limit(50))
    pays = db.scalars(select(Payment).where(Payment.user_id == u.id).order_by(Payment.created_at.desc()).limit(50))
    jobs = db.scalars(select(GenerationJob).where(GenerationJob.user_id == u.id).order_by(GenerationJob.created_at.desc()).limit(50))
    audit(db, actor_id=admin.id, action="user.view", target_type="user", target_id=u.id, ip=client_ip(request))
    db.commit()
    return {"user": _user_row(u, w), "blocked_reason": u.blocked_reason,
            "transactions": [TransactionOut.model_validate(t) for t in txs],
            "payments": [PaymentOut.model_validate(p) for p in pays],
            "jobs": [JobOut.model_validate(j) for j in jobs]}


@router.post("/users/{uid}/block")
def block(uid: uuid.UUID, data: AdminReasonIn, request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    u = _get_user(db, uid)
    if u.id == admin.id:
        raise HTTPException(400, "Você não pode bloquear a própria conta")
    u.is_blocked, u.blocked_reason = True, data.reason
    u.token_version += 1  # encerra sessões ativas
    audit(db, actor_id=admin.id, action="user.block", target_type="user", target_id=u.id, reason=data.reason, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/users/{uid}/unblock")
def unblock(uid: uuid.UUID, data: AdminReasonIn, request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    u = _get_user(db, uid)
    u.is_blocked, u.blocked_reason = False, None
    audit(db, actor_id=admin.id, action="user.unblock", target_type="user", target_id=u.id, reason=data.reason, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/users/{uid}/credits")
def adjust_credits(uid: uuid.UUID, data: AdminCreditAdjustIn, request: Request, key: str = Depends(idempotency_key),
                   admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    u = _get_user(db, uid)
    ikey = f"admin:{admin.id}:{key}"
    desc = f"Ajuste administrativo: {data.reason}"
    prev = db.scalar(select(CreditTransaction).where(CreditTransaction.idempotency_key == ikey))
    if prev:  # repetição idempotente: sem novo lançamento/auditoria
        return {"transaction": TransactionOut.model_validate(prev), "balance": credits.get_wallet(db, u.id).balance}
    try:
        if data.amount > 0:
            tx = credits.add_credits(db, user_id=u.id, amount=data.amount, key=ikey, type_="admin_adjust", description=desc, actor_id=admin.id)
        else:
            tx = credits.debit_credits(db, user_id=u.id, amount=-data.amount, key=ikey, type_="admin_adjust", description=desc, actor_id=admin.id)
    except InsufficientCredits:
        db.rollback()
        raise HTTPException(400, "O ajuste deixaria o saldo negativo") from None
    audit(db, actor_id=admin.id, action="credits.adjust", target_type="user", target_id=u.id, reason=data.reason,
          data={"amount": data.amount, "transaction_id": str(tx.id)}, ip=client_ip(request))
    notify(db, u.id, "credits_adjusted", "Ajuste de créditos", f"{data.amount:+d} créditos: {data.reason}", "/app/creditos",
           dedupe_key=f"credits_adjusted:{tx.id}")
    db.commit()
    return {"transaction": TransactionOut.model_validate(tx), "balance": credits.get_wallet(db, u.id).balance}


@router.get("/jobs")
def jobs(status: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
         admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    stmt = select(GenerationJob)
    if status:
        stmt = stmt.where(GenerationJob.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    items = db.scalars(stmt.order_by(GenerationJob.created_at.desc()).limit(limit).offset(offset))
    return {"items": [_job_admin(j) for j in items], "total": total}


@router.get("/jobs/{job_id}")
def job_detail(job_id: uuid.UUID, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    j = db.get(GenerationJob, job_id)
    if not j:
        raise HTTPException(404, "Job não encontrado")
    res = db.scalar(select(CreditReservation).where(CreditReservation.job_id == j.id))
    return {**_job_admin(j), "reservation": {"amount": res.amount, "status": res.status} if res else None}


@router.post("/jobs/{job_id}/refund")
def refund_job(job_id: uuid.UUID, data: AdminReasonIn, request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    j = db.get(GenerationJob, job_id)
    if not j:
        raise HTTPException(404, "Job não encontrado")
    if j.status != "failed" or j.failure_kind != "technical":
        raise HTTPException(400, "Reembolso permitido apenas para falha técnica comprovada")
    refunded = credits.refund(db, job_id=j.id, reason=f"admin: {data.reason}")
    if refunded:
        j.refund_status = "refunded"
        notify(db, j.user_id, "refund", "Créditos reembolsados", f"{j.cost_credits} créditos devolvidos.", "/app/historico",
               dedupe_key=f"refund:{j.id}")
    audit(db, actor_id=admin.id, action="job.refund", target_type="job", target_id=j.id, reason=data.reason,
          data={"refunded_now": refunded}, ip=client_ip(request))
    db.commit()
    return {"refunded": refunded, "refund_status": j.refund_status}


@router.get("/incidents")
def incidents(limit: int = Query(100, ge=1, le=500), admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    items = db.scalars(select(GenerationJob).where(GenerationJob.failure_kind == "technical")
                       .order_by(GenerationJob.created_at.desc()).limit(limit))
    return {"items": [_job_admin(j) for j in items]}


@router.get("/payments")
def admin_payments(status: str | None = None, limit: int = Query(100, ge=1, le=500), admin: User = Depends(admin_user),
                   db: Session = Depends(get_db)):
    stmt = select(Payment)
    if status:
        stmt = stmt.where(Payment.status == status)
    items = db.scalars(stmt.order_by(Payment.created_at.desc()).limit(limit))
    return {"items": [{**PaymentOut.model_validate(p).model_dump(mode="json"), "user_id": str(p.user_id), "events": p.events} for p in items]}


# ---------- P6: fila manual da reconciliação (registros que a reconciliação automática não resolve)
_RECONCILE_MODELS = {"payment": Payment, "subscription": Subscription}


def _reconcile_item(kind: str, o) -> dict:
    base = {"kind": kind, "id": str(o.id), "user_id": str(o.user_id), "provider": o.provider, "status": o.status,
            "amount_cents": o.amount_cents, "reconcile_attempts": o.reconcile_attempts,
            "created_at": o.created_at.isoformat() if o.created_at else None,
            "updated_at": o.updated_at.isoformat() if o.updated_at else None, "events": (o.events or [])[-15:]}
    if kind == "payment":
        base.update(provider_ref=o.provider_payment_id, label=f"{o.method} · {o.package_id}")
    else:
        base.update(provider_ref=o.provider_subscription_id, label=f"plano {o.plan_id} · {o.billing_cycle}")
    return base


@router.get("/reconciliation/manual")
def reconciliation_manual(limit: int = Query(200, ge=1, le=500), admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Itens na fila manual, com histórico de eventos e trilha de auditoria (somente administradores)."""
    items = []
    for kind, model in _RECONCILE_MODELS.items():
        for o in db.scalars(select(model).where(model.reconcile_state == "manual").order_by(model.updated_at.desc()).limit(limit)):
            trail = db.scalars(select(AdminAuditLog).where(AdminAuditLog.target_type == kind, AdminAuditLog.target_id == str(o.id))
                               .order_by(AdminAuditLog.created_at.desc()).limit(10))
            items.append({**_reconcile_item(kind, o), "audit": [AuditOut.model_validate(a).model_dump(mode="json") for a in trail]})
    return {"items": items}


def _reconcile_target(db: Session, kind: str, rid: uuid.UUID):
    model = _RECONCILE_MODELS.get(kind)
    if model is None:
        raise HTTPException(404, "Tipo inválido")
    o = db.scalar(select(model).where(model.id == rid).with_for_update())
    if o is None:
        raise HTTPException(404, "Registro não encontrado")
    return model, o


@router.post("/reconciliation/{kind}/{rid}/retry")
def reconciliation_retry(kind: str, rid: uuid.UUID, request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Reconsultar agora: volta à fila normal, sem backoff. Só consulta o provedor; nunca cria nem credita sozinho."""
    model, o = _reconcile_target(db, kind, rid)
    prev = o.reconcile_state
    o.reconcile_state, o.reconcile_attempts, o.next_reconcile_at = None, 0, None
    audit(db, actor_id=admin.id, action=f"{kind}.reconcile_retry", target_type=kind, target_id=o.id,
          data={"previous_state": prev}, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/reconciliation/{kind}/{rid}/resolve")
def reconciliation_resolve(kind: str, rid: uuid.UUID, data: AdminReasonIn, request: Request, admin: User = Depends(admin_user),
                           db: Session = Depends(get_db)):
    """Marcar resolvido (com motivo): sai da reconciliação. Não altera status, créditos nem cobranças."""
    model, o = _reconcile_target(db, kind, rid)
    prev = o.reconcile_state
    o.reconcile_state = "done"
    audit(db, actor_id=admin.id, action=f"{kind}.reconcile_resolved", target_type=kind, target_id=o.id, reason=data.reason,
          data={"previous_state": prev}, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.get("/finance")
def finance(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    def s(stmt):
        return db.scalar(stmt) or 0

    by_type = dict(db.execute(select(CreditTransaction.type, func.coalesce(func.sum(CreditTransaction.amount), 0))
                              .group_by(CreditTransaction.type)).all())
    real_ok = (Payment.status == "approved", Payment.is_test.is_(False))
    live_subs = (Subscription.status == "active", Subscription.cancel_at_period_end.is_(False), Subscription.is_test.is_(False))
    mrr_monthly = s(select(func.sum(Subscription.amount_cents)).where(*live_subs, Subscription.billing_cycle == "monthly"))
    mrr_annual = s(select(func.sum(Subscription.amount_cents)).where(*live_subs, Subscription.billing_cycle == "annual"))
    subs_by_plan = [{"plan_id": pid, "plan": pricing.plan_name(pid), "billing_cycle": cyc, "count": n}
                    for pid, cyc, n in db.execute(select(Subscription.plan_id, Subscription.billing_cycle, func.count())
                                                  .where(Subscription.status.in_(("active", "past_due")), Subscription.is_test.is_(False))
                                                  .group_by(Subscription.plan_id, Subscription.billing_cycle)).all()]
    # custo real de API (somente jobs reais) x receita equivalente dos créditos consumidos
    rev_credit = cost_engine.revenue_per_credit_cents()
    ops = []
    # custo: todos os jobs reais (falhas e reembolsos também consomem o fornecedor); receita: só os concluídos
    ok = GenerationJob.status == "succeeded"
    for jt, n, cost_c, cr, lost_c in db.execute(
            select(GenerationJob.type, func.count(case((ok, 1))), func.coalesce(func.sum(GenerationJob.provider_cost_cents), 0),
                   func.coalesce(func.sum(case((ok, GenerationJob.cost_credits), else_=0)), 0),
                   func.coalesce(func.sum(case((ok, 0), else_=GenerationJob.provider_cost_cents)), 0))
            .where(GenerationJob.is_mock.is_(False), GenerationJob.status.in_(("succeeded", "failed")))
            .group_by(GenerationJob.type)).all():
        revenue = cr * rev_credit
        m = None if not cost_c else (round(100 * (1 - cost_c / revenue), 1) if revenue else -100.0)
        ops.append({"type": jt, "jobs": n, "credits": cr, "provider_cost_cents": cost_c, "failed_cost_cents": lost_c,
                    "revenue_equiv_cents": round(revenue),
                    "margin_percent": m, "below_target": m is not None and m < pricing.value("TARGET_MARGIN_PERCENT"),
                    "status": "ok" if m is not None else "pending"})
    api_cost = sum(o["provider_cost_cents"] for o in ops)
    gross = s(select(func.sum(Payment.amount_cents)).where(*real_ok))
    return {
        "mrr_cents": mrr_monthly + round(mrr_annual / 12),
        "mrr_breakdown": {"monthly_cents": mrr_monthly, "annual_as_monthly_cents": round(mrr_annual / 12)},
        "annual_revenue_cents": s(select(func.sum(Payment.amount_cents)).where(*real_ok, Payment.subscription_id.is_not(None),
                                                                                Payment.billing_cycle == "annual")),
        "subscription_revenue_cents": s(select(func.sum(Payment.amount_cents)).where(*real_ok, Payment.subscription_id.is_not(None))),
        "addon_revenue_cents": s(select(func.sum(Payment.amount_cents)).where(*real_ok, Payment.subscription_id.is_(None))),
        "subscribers_by_plan": subs_by_plan,
        "api_cost_cents": api_cost,
        "estimated_margin_percent": round(100 * (1 - api_cost / gross), 1) if gross and api_cost else None,
        "target_margin_percent": pricing.value("TARGET_MARGIN_PERCENT"),
        "revenue_per_credit_cents": round(rev_credit, 4),
        "revenue_sources": cost_engine.revenue_sources(),
        "operations": ops,
        "credits_granted": {"subscription": by_type.get("subscription", 0), "addon": by_type.get("purchase", 0),
                            "welcome": by_type.get("welcome", 0), "admin": max(0, by_type.get("admin_adjust", 0))},
        "credits_expired": -by_type.get("expire", 0),
        "revenue_cents": gross,
        "refunded_cents": s(select(func.sum(Payment.amount_cents)).where(Payment.status == "refunded", Payment.is_test.is_(False))),
        "test_revenue_cents": s(select(func.sum(Payment.amount_cents)).where(Payment.status == "approved", Payment.is_test.is_(True))),
        "payments_by_status": dict(db.execute(select(Payment.status, func.count()).group_by(Payment.status)).all()),
        "credits_issued": by_type.get("purchase", 0) + by_type.get("subscription", 0) + by_type.get("welcome", 0)
        + max(0, by_type.get("admin_adjust", 0)),
        "credits_consumed": s(select(func.sum(CreditReservation.amount)).where(CreditReservation.status == "confirmed")),
        "credits_refunded": by_type.get("refund", 0),
        "ledger_by_type": by_type,
    }


@router.get("/monitoring/billing")
def billing_monitoring(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Saúde da reconciliação financeira: execuções, Redis, fila billing, worker e beat (somente administradores)."""
    from app.services import billing_monitor

    return billing_monitor.check(history=20, db=db)


@router.get("/costs")
def costs(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    rows = db.execute(select(GenerationJob.type, GenerationJob.is_mock, func.count(), func.coalesce(func.sum(GenerationJob.provider_cost_cents), 0),
                             func.coalesce(func.sum(GenerationJob.cost_credits), 0)).group_by(GenerationJob.type, GenerationJob.is_mock)).all()
    return {"items": [{"type": t, "is_mock": m, "jobs": n, "provider_cost_cents": c, "credits_charged": cr} for t, m, n, c, cr in rows]}


@router.get("/providers")
def providers(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    cfg = {c.kind: c for c in db.scalars(select(ProviderConfig))}
    out = []
    for kind, st in registry.status().items():
        c = cfg.get(kind)
        out.append({"kind": kind, **st, "enabled": c.enabled if c else True, "options": c.options if c else {},
                    "cost_per_unit_cents": c.cost_per_unit_cents if c else 0})
    return {"items": out}


@router.put("/providers/{kind}")
def update_provider(kind: str, data: AdminProviderUpdateIn, request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    if kind not in registry.status():
        raise HTTPException(404, "Provedor desconhecido")
    if data.options and any(any(w in k.lower() for w in ("key", "secret", "token", "password")) for k in data.options):
        raise HTTPException(400, "Segredos não podem ser salvos no banco; use variáveis de ambiente")
    c = db.scalar(select(ProviderConfig).where(ProviderConfig.kind == kind))
    if not c:
        c = ProviderConfig(kind=kind, enabled=True, options={})
        db.add(c)
    changes = data.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(c, k, v)
    audit(db, actor_id=admin.id, action="provider.update", target_type="provider", target_id=kind, data=changes, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.get("/audit-logs")
def audit_logs(limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), admin: User = Depends(admin_user),
               db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(AdminAuditLog))
    items = db.scalars(select(AdminAuditLog).order_by(AdminAuditLog.created_at.desc()).limit(limit).offset(offset))
    return {"items": [AuditOut.model_validate(a) for a in items], "total": total}


@router.post("/announcements", status_code=201)
def announce(data: AnnouncementIn, request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Aviso administrativo para todos os usuários ativos (categoria travada: não pode ser desativada)."""
    sent = broadcast(db, data.title.strip(), data.body.strip(), data.link, admin.id)
    audit(db, actor_id=admin.id, action="notification.announce", target_type="system", target_id=None, reason=data.title,
          data={"recipients": sent, "link": data.link}, ip=client_ip(request))
    db.commit()
    return {"recipients": sent}


# ---------------------------------------------------------------- moderação
@router.get("/reports")
def reports(status: str = Query("open", pattern="^(open|resolved|dismissed)$"),
            target_type: str | None = Query(None, pattern="^(post|comment|message)$"),
            limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
            admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    return moderation.queue(db, status, target_type, limit, offset)


@router.get("/reports/summary")
def reports_summary(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    return moderation.summary(db)


@router.post("/reports/resolve")
def resolve_report(data: ModerationResolveIn, request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    return moderation.resolve(db, admin, data.target_type, data.target_id, data.action, data.reason.strip(),
                              data.block_author, client_ip(request))


@router.post("/community/posts/{post_id}/restore", status_code=204)
def restore_post(post_id: uuid.UUID, data: AdminReasonIn, request: Request, admin: User = Depends(admin_user),
                 db: Session = Depends(get_db)):
    moderation.restore_post(db, admin, post_id, data.reason, client_ip(request))


# ---------------------------------------------------------------- métricas
@router.get("/metrics")
def metrics(days: int = Query(30, ge=7, le=90), admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=days)
    start = since.date()
    keys = [(start + timedelta(days=i + 1)).isoformat() for i in range(days)]

    def daily(col, value, *where):
        day = func.date(col)
        rows = db.execute(select(day, value).where(col >= since, *where).group_by(day)).all()
        found = {str(d): int(v or 0) for d, v in rows}
        return [found.get(k, 0) for k in keys]

    consumed = (select(GenerationJob.type, func.coalesce(func.sum(CreditReservation.amount), 0))
                .join(GenerationJob, GenerationJob.id == CreditReservation.job_id)
                .where(CreditReservation.status == "confirmed", CreditReservation.created_at >= since)
                .group_by(GenerationJob.type))
    by_tool = {"clipes": 0, "video_3d": 0}
    for jt, amount in db.execute(consumed).all():
        by_tool["clipes" if jt.startswith("clips_") else "video_3d"] += int(amount or 0)
    active_subs = select(Subscription).where(Subscription.status.in_(("active", "past_due")), Subscription.is_test.is_(False))
    return {
        "days": keys,
        "series": {
            "signups": daily(User.created_at, func.count()),
            "revenue_cents": daily(Payment.approved_at, func.sum(Payment.amount_cents), Payment.status == "approved",
                                   Payment.is_test.is_(False)),
            "credits_consumed": daily(CreditReservation.created_at, func.sum(CreditReservation.amount),
                                      CreditReservation.status == "confirmed"),
            "jobs": daily(GenerationJob.created_at, func.count()),
            "posts": daily(CommunityPost.created_at, func.count()),
            "chat_messages": daily(ChatMessage.created_at, func.count()),
        },
        "totals": {
            "credits_consumed_by_tool": by_tool,
            "subscriptions_active": db.scalar(select(func.count()).select_from(active_subs.subquery())),
            "mrr_cents": db.scalar(select(func.coalesce(func.sum(Subscription.amount_cents), 0)).where(
                Subscription.status == "active", Subscription.cancel_at_period_end.is_(False), Subscription.is_test.is_(False))),
            "posts_active": db.scalar(select(func.count()).select_from(CommunityPost).where(CommunityPost.status == "active")),
            "comments_period": db.scalar(select(func.count()).select_from(CommunityComment).where(CommunityComment.created_at >= since)),
            "reports_open": moderation.summary(db)["total"],
        },
    }


# ---------------------------------------------------------------- assinaturas
@router.get("/subscriptions")
def admin_subscriptions(status: str | None = Query(None, pattern="^(pending|active|past_due|canceled)$"),
                        limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                        admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    stmt = select(Subscription, User.email, UserProfile.name).join(User, User.id == Subscription.user_id) \
        .join(UserProfile, UserProfile.user_id == User.id)
    if status:
        stmt = stmt.where(Subscription.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(Subscription.updated_at.desc()).limit(limit).offset(offset)).all()
    return {"items": [{**subscriptions.serialize(sub), "user": {"id": str(sub.user_id), "email": email, "name": name}}
                      for sub, email, name in rows], "total": total}


# ---------------------------------------------------------------- preços
def _pricing_payload(db: Session) -> dict:
    stored = {r.key: r for r in db.scalars(select(AppSetting))}
    from app.core.config import get_settings

    s = get_settings()
    values = [{"key": k, "label": label, "group": group, "min": lo, "max": hi, "default": int(getattr(s, k)),
               "value": pricing.value(k), "overridden": k in stored} for k, (label, group, lo, hi) in pricing.EDITABLE.items()]
    return {"values": values, "packages": pricing.packages(include_inactive=True), "plans": pricing.plans(include_inactive=True),
            "free_plan": pricing.free_plan(),
            "model_costs": cost_engine.model_costs(), "story_cost_model": (cost_engine.selected_story_model() or {}).get("id"),
            "revenue_sources": cost_engine.revenue_sources(),
            "revenue_per_credit_cents": round(cost_engine.revenue_per_credit_cents(), 4),
            "margin_formula": "créditos = custo ÷ (receita por crédito × (1 − margem alvo))",
            "packages_overridden": "PACKAGES" in stored, "plans_overridden": "PLANS" in stored,
            "updated_at": max((r.updated_at for r in stored.values()), default=None)}


@router.get("/pricing")
def get_admin_pricing(admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    pricing.invalidate()
    return _pricing_payload(db)


@router.put("/pricing")
def update_pricing(data: PricingUpdateIn, request: Request, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    unknown = set(data.values) - set(pricing.EDITABLE)
    if unknown:
        raise HTTPException(422, f"Chaves inválidas: {', '.join(sorted(unknown))}")
    before, after = {}, {}

    def put(key, val):
        row = db.get(AppSetting, key)
        before[key] = row.value if row else None
        if val is None:
            if row:
                db.delete(row)
        elif row:
            row.value, row.updated_by = val, admin.id
        else:
            db.add(AppSetting(key=key, value=val, updated_by=admin.id))
        after[key] = val

    for k, v in data.values.items():
        lo, hi = pricing.EDITABLE[k][2:]
        if v is not None and not lo <= v <= hi:
            raise HTTPException(422, f"{pricing.EDITABLE[k][0]}: use um valor entre {lo} e {hi}")
        put(k, v)
    if data.reset_packages:
        put("PACKAGES", None)
    elif data.packages is not None:
        put("PACKAGES", [p.model_dump() for p in data.packages])
    if data.reset_plans or data.plans is not None:
        # Plano com assinantes não pode sumir da configuração (renovação, nome e troca dependem dele): desative-o.
        new_ids = {p["id"] for p in pricing.default_plans()} if data.reset_plans else {p.id for p in data.plans}
        in_use = set()
        for pid, pending in db.execute(select(Subscription.plan_id, Subscription.pending_plan_id)
                                       .where(Subscription.status != "canceled")).all():
            in_use |= {pid, pending} - {None}
        missing = sorted(in_use - new_ids)
        if missing:
            raise HTTPException(422, f"Plano(s) com assinantes não podem ser removidos: {', '.join(missing)}. "
                                     "Desative-os (ativo = não) para parar novas vendas.")
    if data.reset_plans:
        put("PLANS", None)
    elif data.plans is not None:
        if sum(1 for p in data.plans if p.recommended and p.active) > 1:
            raise HTTPException(422, "Marque no máximo um plano como recomendado")
        put("PLANS", [p.model_dump() for p in data.plans])
    if data.model_costs is not None:
        ids = [m.id for m in data.model_costs]
        if len(ids) != len(set(ids)):
            raise HTTPException(422, "IDs de modelo repetidos")
        put("MODEL_COSTS", [m.model_dump() for m in data.model_costs] or None)
    if data.story_cost_model is not None:
        known = {m.id for m in data.model_costs} if data.model_costs is not None else {m["id"] for m in cost_engine.model_costs()}
        if data.story_cost_model and data.story_cost_model not in known:
            raise HTTPException(422, "Modelo de custo do Vídeo 3D não cadastrado")
        put("STORY_COST_MODEL", data.story_cost_model or None)
    if not after:
        raise HTTPException(422, "Nenhuma alteração enviada")
    audit(db, actor_id=admin.id, action="pricing.update", target_type="system", target_id=None, reason=data.reason,
          data={"before": before, "after": after}, ip=client_ip(request))
    db.commit()
    pricing.invalidate()
    return _pricing_payload(db)
