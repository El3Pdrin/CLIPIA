"""Assinatura única por usuário, mensal ou anual.

- O status vem SEMPRE do provedor (webhook → consulta à API), nunca do frontend.
- Cada cobrança aprovada vira um Payment (idempotency_key subcharge:{id}).
- Créditos de assinatura ACUMULAM enquanto a assinatura estiver ativa (lotes de origem "subscription").
- Plano anual: pagamento antecipado; os créditos são liberados mês a mês (ciclo de 30/31 dias a partir da aprovação).
- Troca de plano (upgrade/downgrade): vale a partir da próxima cobrança, sem cobrança proporcional nem dupla.
- Cancelar interrompe as próximas cobranças; o plano segue ativo até o fim do período já pago.
  Depois do fim, os créditos de assinatura seguem a política SUBSCRIPTION_CREDITS_EXPIRE_DAYS_AFTER_END
  (0 = continuam válidos).
"""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, NotFound, UserInputError
from app.models import Payment, Subscription, User, utcnow
from app.providers import registry
from app.services import credits, payments, pricing
from app.services.notifications import notify
from app.services.payments import add_months

SUB_STATUS = {"authorized": "active", "pending": "pending", "paused": "past_due", "cancelled": "canceled"}
CYCLES = ("monthly", "annual")


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt and dt.tzinfo is None else dt


def _event(sub: Subscription, kind: str, **data) -> None:
    sub.events = [*(sub.events or []), {"ts": utcnow().isoformat(), "kind": kind, **data}][-50:]


def after_end_policy_text() -> str:
    days = pricing.value("SUBSCRIPTION_CREDITS_EXPIRE_DAYS_AFTER_END")
    if days <= 0:
        return "Seus créditos acumulados continuam válidos após o fim do plano."
    return f"Seus créditos de assinatura continuam válidos por {days} dias após o fim do plano."


def _on_ended(db: Session | None, sub: Subscription) -> None:
    """Aplica a política de validade dos créditos de assinatura após o encerramento."""
    days = pricing.value("SUBSCRIPTION_CREDITS_EXPIRE_DAYS_AFTER_END")
    if db is None or days <= 0:
        return
    end = _aware(sub.current_period_end) or utcnow()
    credits.set_lots_expiry(db, subscription_id=sub.id, expires_at=max(end, utcnow()) + timedelta(days=days))


def _expire(sub: Subscription | None, db: Session | None = None) -> None:
    if sub and sub.status == "active" and sub.cancel_at_period_end and _aware(sub.current_period_end) \
            and _aware(sub.current_period_end) <= utcnow():
        sub.status = "canceled"
        _event(sub, "expired")
        _on_ended(db, sub)


def current(db: Session, user: User) -> Subscription | None:
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    _expire(sub, db)
    return sub


def is_active(db: Session, user: User) -> bool:
    sub = current(db, user)
    return bool(sub and sub.status in ("active", "past_due"))


def refresh(db: Session, sub: Subscription) -> Subscription:
    """Consulta o provedor quando a assinatura ainda aguarda confirmação (retorno do checkout)."""
    if sub.status == "pending" and sub.provider_subscription_id and sub.provider != "mock":
        return apply_provider_subscription(db, registry.get_payment().get_subscription(sub.provider_subscription_id), "poll") or sub
    return sub


def start(db: Session, user: User, plan_id: str, cycle: str = "monthly", method: str = "card",
          cpf_cnpj: str | None = None) -> Subscription:
    if cycle not in CYCLES:
        raise UserInputError("Ciclo de cobrança inválido")
    plan = pricing.get_plan(plan_id)
    amount = pricing.plan_charge(plan, cycle)
    provider = registry.get_payment()
    payments.ensure_live(provider)
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id).with_for_update())
    _expire(sub, db)
    if sub and sub.status in ("active", "past_due"):
        if sub.cancel_at_period_end:
            raise Conflict("Sua assinatura atual segue ativa até o fim do período. Assine novamente quando ela terminar.")
        raise Conflict("Você já possui uma assinatura. Use \"Trocar plano\" para mudar de plano.")
    if sub and sub.status == "pending":
        if sub.plan_id == plan["id"] and sub.billing_cycle == cycle and sub.provider == provider.name \
                and (sub.checkout_url or provider.is_mock):
            return sub  # idempotente: mesmo plano, mesmo ciclo, mesmo checkout
        if payments.provider_call_in_progress(sub.events):
            raise Conflict("Assinatura em criação. Aguarde alguns segundos e tente novamente.")
        if sub.provider_subscription_id:
            try:
                registry.get_payment().cancel_subscription(sub.provider_subscription_id)
            except Exception:  # checkout abandonado: falha ao cancelar não impede novo checkout
                _event(sub, "cancel_pending_failed")
    customer_id = payments.ensure_customer(db, user, provider, cpf_cnpj)
    if not sub:
        sub = Subscription(user_id=user.id, events=[])
        db.add(sub)
    sub.plan_id, sub.status, sub.provider, sub.billing_cycle = plan["id"], "pending", provider.name, cycle
    sub.monthly_credits, sub.amount_cents, sub.is_test = plan["monthly_credits"], amount, payments.is_test_mode(provider)
    sub.provider_subscription_id = sub.provider_status = sub.checkout_url = sub.pending_plan_id = None
    sub.cancel_at_period_end, sub.canceled_at, sub.current_period_end = False, None, None
    _event(sub, "creating", provider=provider.name)
    try:
        db.commit()  # registro local ANTES da assinatura no provedor (webhooks localizam pela externalReference)
    except IntegrityError:
        db.rollback()
        raise Conflict("Assinatura em criação. Tente novamente.") from None
    extra = {"customer_id": customer_id, "method": method} if provider.needs_customer else {}
    try:
        data = provider.create_subscription(subscription=sub, plan=plan, payer_email=user.email, amount_cents=amount,
                                            frequency_months=12 if cycle == "annual" else 1, **extra)
    except Exception:
        db.rollback()
        _event(sub, "create_failed", provider=provider.name)  # segue pendente; nova tentativa recria o checkout
        db.commit()
        raise
    sub.provider_subscription_id = data.get("provider_subscription_id")
    sub.checkout_url = data.get("checkout_url")
    sub.provider_status = data.get("provider_status")
    _event(sub, "created", plan=plan["id"], cycle=cycle, provider=provider.name, method=method)
    db.commit()
    return sub


def change_plan(db: Session, user: User, plan_id: str) -> Subscription:
    """Agenda a troca de plano para a próxima cobrança (mesmo ciclo). Escolher o plano atual desfaz a troca."""
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id).with_for_update())
    _expire(sub, db)
    if not sub or sub.status not in ("active", "past_due"):
        raise NotFound("Nenhuma assinatura ativa")
    if sub.cancel_at_period_end:
        raise Conflict("Sua assinatura está cancelada e termina no fim do período. Assine novamente depois.")
    target = pricing.get_plan(plan_id)
    keep = target["id"] == sub.plan_id
    if keep and not sub.pending_plan_id:
        raise Conflict("Este já é o seu plano atual")
    amount = sub.amount_cents if keep else pricing.plan_charge(target, sub.billing_cycle)
    if sub.provider_subscription_id:
        registry.get_payment().update_subscription_amount(
            sub.provider_subscription_id, amount, f"Plano {target['name']} ({target['monthly_credits']} créditos/mês)")
    old = sub.pending_plan_id
    sub.pending_plan_id = None if keep else target["id"]
    _event(sub, "plan_change_canceled" if keep else "plan_change_scheduled", plan=target["id"], previous=old)
    if not keep:
        end = _aware(sub.current_period_end)
        notify(db, sub.user_id, "subscription_plan_change", "Troca de plano agendada",
               f"O plano {target['name']} passa a valer na próxima cobrança"
               + (f" ({end.strftime('%d/%m/%Y')})" if end else "") + ". Nada é cobrado agora.", "/app/creditos",
               dedupe_key=f"subscription_plan_change:{sub.id}:{target['id']}:{len(sub.events or [])}")
    db.commit()
    return sub


def cancel(db: Session, user: User) -> Subscription:
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id).with_for_update())
    _expire(sub, db)
    if not sub or sub.status == "canceled" or sub.cancel_at_period_end:
        raise NotFound("Nenhuma assinatura ativa para cancelar")
    if sub.provider_subscription_id:
        registry.get_payment().cancel_subscription(sub.provider_subscription_id)  # falha → erro, nada muda localmente
    _mark_canceled(db, sub, "user")
    db.commit()
    return sub


def _mark_canceled(db: Session, sub: Subscription, source: str) -> None:
    if sub.status == "canceled" or sub.cancel_at_period_end:
        return
    sub.canceled_at = utcnow()
    sub.pending_plan_id = None
    end = _aware(sub.current_period_end)
    policy = after_end_policy_text()
    if sub.status in ("active", "past_due") and end and end > utcnow():
        sub.cancel_at_period_end = True
        body = f"Seu plano segue ativo até {end.strftime('%d/%m/%Y')}. {policy}"
    else:
        sub.status = "canceled"
        body = f"Nenhuma nova cobrança será feita. {policy}"
        _on_ended(db, sub)
    _event(sub, "canceled", source=source)
    notify(db, sub.user_id, "subscription_canceled", "Assinatura cancelada", body, "/app/creditos",
           dedupe_key=f"subscription_canceled:{sub.id}:{sub.canceled_at.isoformat()}")


def apply_provider_subscription(db: Session, info: dict, source: str) -> Subscription | None:
    try:
        sid = uuid.UUID(str(info.get("external_reference")))
    except (TypeError, ValueError):
        return None
    sub = db.scalar(select(Subscription).where(Subscription.id == sid).with_for_update())
    if not sub:
        return None
    if sub.provider_subscription_id and str(info.get("id")) != sub.provider_subscription_id:
        _event(sub, "id_mismatch", got=str(info.get("id")), source=source)  # checkout antigo/abandonado
        db.commit()
        return sub
    st = str(info.get("status"))
    sub.provider_status = st
    new = SUB_STATUS.get(st, sub.status)
    _event(sub, "status", status=st, source=source)
    if new == "active" and sub.status in ("pending", "past_due"):
        first = sub.status == "pending"
        sub.status = "active"
        sub.started_at = sub.started_at or utcnow()
        if first:
            notify(db, sub.user_id, "subscription_activated", "Assinatura ativada",
                   f"Plano {pricing.plan_name(sub.plan_id)}: {sub.monthly_credits} créditos por mês (acumulam).", "/app/creditos",
                   dedupe_key=f"subscription_activated:{sub.provider_subscription_id}")
    elif new == "past_due" and sub.status == "active":
        sub.status = "past_due"
    elif new == "canceled":
        _mark_canceled(db, sub, source)
    db.commit()
    return sub


def _apply_pending_plan(sub: Subscription, amount) -> None:
    """Troca agendada: passa a valer quando chega a cobrança com o valor do novo plano."""
    if not sub.pending_plan_id or amount is None:
        return
    try:
        target = pricing.get_plan(sub.pending_plan_id, include_inactive=True)
        new_amount = pricing.plan_charge(target, sub.billing_cycle)
    except pricing.PricingError:
        return
    if round(float(amount) * 100) == new_amount:
        _event(sub, "plan_changed", previous=sub.plan_id, plan=target["id"])
        sub.plan_id, sub.monthly_credits, sub.amount_cents, sub.pending_plan_id = \
            target["id"], target["monthly_credits"], new_amount, None


def apply_charge(db: Session, info: dict, source: str) -> Payment | None:
    """Cobrança recorrente consultada no provedor → Payment idempotente → créditos uma única vez por ciclo."""
    sub = db.scalar(select(Subscription).where(Subscription.provider_subscription_id == str(info.get("subscription_id")))
                    .with_for_update())
    if not sub:
        return None
    key = f"subcharge:{info['id']}"[:100]
    p = db.scalar(select(Payment).where(Payment.user_id == sub.user_id, Payment.idempotency_key == key).with_for_update())
    if not p:
        _apply_pending_plan(sub, info.get("transaction_amount"))
        annual = sub.billing_cycle == "annual"
        p = Payment(user_id=sub.user_id, provider=sub.provider, provider_payment_id=str(info["id"])[:64], method="subscription",
                    package_id=sub.plan_id, credits=sub.monthly_credits * (12 if annual else 1), amount_cents=sub.amount_cents,
                    status="pending", idempotency_key=key, is_test=sub.is_test, events=[], subscription_id=sub.id,
                    billing_cycle=sub.billing_cycle)
        try:
            with db.begin_nested():
                db.add(p)
                db.flush()
        except IntegrityError:
            p = db.scalar(select(Payment).where(Payment.user_id == sub.user_id, Payment.idempotency_key == key))
    done = payments.apply_status(db, p, info.get("status") or "pending", info.get("transaction_amount"),
                                 info.get("provider_status"), source)
    if done == "approved":
        base = max(_aware(sub.current_period_end) or utcnow(), utcnow())
        sub.current_period_end = add_months(base, 12 if p.billing_cycle == "annual" else 1)
        sub.started_at = sub.started_at or utcnow()
        if sub.status in ("pending", "past_due"):
            sub.status = "active"
        _event(sub, "charge_approved", payment_id=str(p.id))
    elif done == "rejected" and sub.status == "active":
        sub.status = "past_due"
        _event(sub, "charge_rejected", payment_id=str(p.id))
        notify(db, sub.user_id, "subscription_past_due", "Assinatura com pagamento pendente",
               "Não conseguimos cobrar sua assinatura. Atualize o meio de pagamento.", "/app/creditos",
               dedupe_key=f"subscription_past_due:{p.id}")
    db.commit()
    return p


def grant_due(db: Session, user_id=None) -> int:
    """Libera os ciclos mensais já vencidos de planos anuais pagos (idempotente). Não faz commit."""
    q = select(Payment).where(Payment.method == "subscription", Payment.billing_cycle == "annual", Payment.status == "approved",
                              Payment.approved_at >= utcnow() - timedelta(days=400))
    if user_id is not None:
        q = q.where(Payment.user_id == user_id)
    n = 0
    for p in db.scalars(q).all():
        n += payments.grant_subscription_cycles(db, p)
    return n


def mock_charge(db: Session, user: User) -> Subscription:
    """Somente com PAYMENT_PROVIDER=mock: simula a confirmação no provedor e uma cobrança aprovada."""
    sub = current(db, user)
    if not sub or sub.provider != "mock" or sub.status == "canceled" or sub.cancel_at_period_end:
        raise NotFound("Nenhuma assinatura de teste ativa")
    provider = registry.get_payment()
    if sub.status == "pending":
        provider.set_subscription_status(sub.provider_subscription_id, "authorized")
        apply_provider_subscription(db, provider.get_subscription(sub.provider_subscription_id), "mock")
    amount = (provider._subs.get(sub.provider_subscription_id) or {}).get("amount_cents") or sub.amount_cents
    cid = provider.add_charge(sub.provider_subscription_id, amount)
    apply_charge(db, provider.get_subscription_charge(cid), "mock")
    db.refresh(sub)
    return sub


def sandbox_charge(db: Session, user: User) -> Subscription:
    """Somente Asaas Sandbox: simula o pagamento da cobrança pendente e lê o resultado de volta na API."""
    sub = current(db, user)
    provider = registry.get_payment()
    if not sub or sub.provider != "asaas" or sub.status == "canceled" or sub.cancel_at_period_end or not sub.provider_subscription_id:
        raise NotFound("Nenhuma assinatura de teste ativa")
    if not getattr(provider, "is_test", False) or get_settings().ENV == "production":
        raise NotFound("Indisponível")
    first = provider.first_subscription_payment(sub.provider_subscription_id)
    if not first:
        raise NotFound("Nenhuma cobrança gerada ainda para esta assinatura")
    if payments.normalize_pending(first.get("status")):
        provider.sandbox_confirm(str(first["id"]))
    apply_charge(db, provider.get_subscription_charge(str(first["id"])), "sandbox")
    db.refresh(sub)
    return sub


def next_grant(db: Session, sub: Subscription | None) -> dict | None:
    """Próxima liberação de créditos de assinatura prevista (somente informativo)."""
    if not sub or sub.status not in ("active", "past_due"):
        return None
    end = _aware(sub.current_period_end)
    if sub.billing_cycle == "annual":
        p = db.scalar(select(Payment).where(Payment.subscription_id == sub.id, Payment.billing_cycle == "annual",
                                            Payment.status == "approved").order_by(Payment.approved_at.desc()))
        if p and p.approved_at:
            for k in range(1, 12):
                at = add_months(_aware(p.approved_at), k)
                if at > utcnow():
                    return {"at": at.isoformat(), "credits": p.credits // 12}
        if sub.cancel_at_period_end or not end:
            return None
        return {"at": end.isoformat(), "credits": sub.monthly_credits}
    if sub.cancel_at_period_end or not end:
        return None
    credits_next = sub.monthly_credits
    if sub.pending_plan_id:
        try:
            credits_next = pricing.get_plan(sub.pending_plan_id, include_inactive=True)["monthly_credits"]
        except pricing.PricingError:
            pass
    return {"at": end.isoformat(), "credits": credits_next}


def serialize(sub: Subscription | None, db: Session | None = None) -> dict | None:
    if not sub:
        return None
    end = _aware(sub.current_period_end)
    pending = None
    next_amount = sub.amount_cents
    if sub.pending_plan_id:
        # Troca agendada: vale a partir da próxima cobrança (fim do período atual); nada muda antes disso.
        pending = {"id": sub.pending_plan_id, "name": pricing.plan_name(sub.pending_plan_id),
                   "effective_at": end.isoformat() if end else None}
        try:
            target = pricing.get_plan(sub.pending_plan_id, include_inactive=True)
            next_amount = pricing.plan_charge(target, sub.billing_cycle)
            pending.update(monthly_credits=target["monthly_credits"], amount_cents=next_amount,
                           price_label=pricing.brl(next_amount))
        except pricing.PricingError:
            pass
    next_charge = None
    if sub.status in ("active", "past_due") and not sub.cancel_at_period_end:
        next_charge = {"at": end.isoformat() if end else None, "amount_cents": next_amount,
                       "price_label": pricing.brl(next_amount), "plan_id": sub.pending_plan_id or sub.plan_id}
    return {"id": str(sub.id), "plan_id": sub.plan_id, "plan_name": pricing.plan_name(sub.plan_id), "status": sub.status,
            "provider": sub.provider, "monthly_credits": sub.monthly_credits, "amount_cents": sub.amount_cents,
            "price_label": pricing.brl(sub.amount_cents), "billing_cycle": sub.billing_cycle, "checkout_url": sub.checkout_url,
            "current_period_end": end.isoformat() if end else None, "cancel_at_period_end": sub.cancel_at_period_end,
            "canceled_at": _aware(sub.canceled_at).isoformat() if sub.canceled_at else None,
            "started_at": _aware(sub.started_at).isoformat() if sub.started_at else None, "is_test": sub.is_test,
            "pending_plan": pending, "next_charge": next_charge, "next_grant": next_grant(db, sub) if db is not None else None,
            "after_end_policy": after_end_policy_text()}
