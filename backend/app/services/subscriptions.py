"""Assinatura única por usuário, mensal ou anual.

- O status vem SEMPRE do provedor (webhook → consulta à API), nunca do frontend.
- Cada cobrança aprovada vira um Payment (idempotency_key subcharge:{id}).
- Créditos de assinatura ACUMULAM enquanto a assinatura estiver ativa (lotes de origem "subscription").
- Plano anual: pagamento antecipado; os créditos são liberados mês a mês (ciclo de 30/31 dias a partir da aprovação).
- Upgrade (plano mais caro): aplicado na hora, mas SOMENTE após o pagamento confirmado da diferença proporcional
  (cobrança avulsa no provedor). Downgrade: agendado para a próxima cobrança (pela data de vencimento), sem cobrança.
- Cancelar interrompe as próximas cobranças; o plano segue ativo até o fim do período já pago.
  Depois do fim, os créditos de assinatura seguem a política SUBSCRIPTION_CREDITS_EXPIRE_DAYS_AFTER_END
  (0 = continuam válidos).
"""
import logging
import time as _time
import uuid
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, NotFound, ProviderError, ProviderNotConfigured, UserInputError
from app.models import Payment, Subscription, SubscriptionChange, User, utcnow
from app.providers import registry
from app.services import credits, payments, pricing
from app.services.audit import audit
from app.services.notifications import notify
from app.services.payments import add_months

log = logging.getLogger("subscriptions")
UPGRADE_PROVIDERS = ("asaas", "mock")
DUE_TOLERANCE = timedelta(days=5)  # cobrança com vencimento a partir de (fim do período - 5 dias) é a do próximo ciclo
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


def fill_invoice(db: Session, sub: Subscription, provider) -> bool:
    """Link da fatura buscado DEPOIS de gravar o id da assinatura. Não faz commit. Falha não desfaz a assinatura:
    a próxima consulta (tela de assinatura) tenta de novo."""
    if sub.checkout_url or not sub.provider_subscription_id or sub.status != "pending" or sub.provider != provider.name:
        return True
    try:
        sub.checkout_url = provider.subscription_invoice(sub.provider_subscription_id)
    except Exception as exc:  # assinatura existe: nunca tratar como "não criada"
        if (sub.events or [{}])[-1].get("kind") != "extras_failed":
            _event(sub, "extras_failed", error=type(exc).__name__)
        log.warning("Assinatura %s: fatura ainda indisponível (%s)", sub.id, type(exc).__name__)
        return False
    return True


def _fill_pending_upgrade(db: Session, sub: Subscription, provider) -> None:
    ch = _pending_change(db, sub)
    p = db.get(Payment, ch.payment_id) if ch else None
    if p and p.status == "pending" and not p.pix_qr_code and p.provider == provider.name:
        payments.fill_extras(db, p, provider)


def refresh(db: Session, sub: Subscription) -> Subscription:
    """Consulta o provedor quando a assinatura ainda aguarda confirmação (retorno do checkout) e completa
    fatura/QR Code que não puderam ser buscados logo após a criação."""
    provider = registry.get_payment()
    if sub.provider == provider.name and not provider.is_mock:
        fill_invoice(db, sub, provider)
        _fill_pending_upgrade(db, sub, provider)
    if sub.status == "pending" and sub.provider_subscription_id and sub.provider != "mock":
        return apply_provider_subscription(db, provider.get_subscription(sub.provider_subscription_id), "poll") or sub
    return sub


PROVIDER_CYCLES = {"MONTHLY": "monthly", "YEARLY": "annual"}


def _store_created(sub: Subscription, data: dict) -> None:
    sub.provider_subscription_id = data.get("provider_subscription_id")
    sub.checkout_url = data.get("checkout_url")
    sub.provider_status = data.get("provider_status")


def _attempt_since(sub: Subscription) -> date | None:
    """Data (com 1 dia de folga para fuso) da última tentativa de criação registrada neste registro local."""
    for e in reversed(sub.events or []):
        if e.get("kind") == "creating" and e.get("ts"):
            try:
                return (datetime.fromisoformat(e["ts"]) - timedelta(days=1)).date()
            except ValueError:
                return None
    return None


def find_lost_subscription(db: Session, sub: Subscription, provider) -> dict | None:
    """Assinatura ATIVA criada no provedor nesta tentativa cuja resposta se perdeu (busca pela externalReference,
    filtrada por status e data). Nunca cria nem cancela nada aqui. Mais de uma candidata → revisão manual."""
    found = provider.find_subscription_by_reference(str(sub.id), created_since=_attempt_since(sub))
    if found and found.get("ambiguous"):
        if not any(e.get("kind") == "needs_review" and e.get("ids") == found["ids"] for e in sub.events or []):
            _event(sub, "needs_review", ids=found["ids"])
            audit(db, actor_id=None, action="subscription.ambiguous_provider_subscriptions", target_type="subscription",
                  target_id=sub.id, data={"provider_subscription_ids": found["ids"], "action": "revisar e cancelar a excedente"})
            log.error("Assinatura %s: %s assinaturas ativas no gateway para a mesma tentativa (revisão manual)",
                      sub.id, len(found["ids"]))
    return found


def _matches(found: dict, sub: Subscription) -> bool:
    amount = found.get("amount")
    return (amount is None or round(float(amount) * 100) == sub.amount_cents) \
        and PROVIDER_CYCLES.get(str(found.get("cycle") or "").upper(), sub.billing_cycle) == sub.billing_cycle


def cancel_confirmed(provider, provider_subscription_id: str) -> bool:
    """Cancela no provedor e CONFIRMA lendo a assinatura de volta (removida ou inativa). Falha → False (nova tentativa)."""
    try:
        provider.cancel_subscription(provider_subscription_id)
        return provider.get_subscription(provider_subscription_id).get("status") == "cancelled"
    except (ProviderError, ProviderNotConfigured) as e:
        log.warning("Cancelamento da assinatura %s no gateway não confirmado: %s", provider_subscription_id, e.message)
        return False


def _drop_orphan(db: Session, sub: Subscription, provider, found: dict, reason: str) -> None:
    """Cancela no provedor uma assinatura sem uso (checkout perdido/diferente) e confirma o cancelamento.
    Sem confirmação levanta erro: nada novo é criado enquanto a anterior puder seguir ativa."""
    psid = found["provider_subscription_id"]
    if not cancel_confirmed(provider, psid):
        _event(sub, "cancel_unconfirmed", provider_subscription_id=psid, reason=reason)
        raise ProviderError("Cancelamento da assinatura anterior ainda não confirmado pelo gateway", provider=provider.name)
    _event(sub, "orphan_canceled", provider_subscription_id=psid, reason=reason)
    audit(db, actor_id=None, action="subscription.orphan_canceled", target_type="subscription", target_id=sub.id,
          data={"provider_subscription_id": psid, "reason": reason})


def _seen_key(sub: Subscription | None, key: str | None, kinds: tuple[str, ...]) -> bool:
    """E12: a mesma Idempotency-Key já produziu esta operação (registrada nos eventos da assinatura)?"""
    return bool(sub and key and any(e.get("key") == key and e.get("kind") in kinds for e in sub.events or []))


def start(db: Session, user: User, plan_id: str, cycle: str = "monthly", method: str = "card",
          cpf_cnpj: str | None = None, idem_key: str | None = None) -> Subscription:
    if cycle not in CYCLES:
        raise UserInputError("Ciclo de cobrança inválido")
    plan = pricing.get_plan(plan_id)
    amount = pricing.plan_charge(plan, cycle)
    provider = registry.get_payment()
    payments.ensure_live(provider)
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id).with_for_update())
    _expire(sub, db)
    key = (idem_key or "")[:100] or None
    if _seen_key(sub, key, ("created", "recovered")) and (sub.status in ("active", "past_due") or sub.status == "pending"
                                                           and (sub.checkout_url or sub.provider_subscription_id)):
        return sub  # mesma requisição repetida (duplo clique, reenvio): mesma assinatura, nada é criado
    if sub and sub.status in ("active", "past_due"):
        if sub.cancel_at_period_end:
            raise Conflict("Sua assinatura atual segue ativa até o fim do período. Assine novamente quando ela terminar.")
        raise Conflict("Você já possui uma assinatura. Use \"Trocar plano\" para mudar de plano.")
    if sub and sub.status == "pending":
        if sub.plan_id == plan["id"] and sub.billing_cycle == cycle and sub.provider == provider.name \
                and (sub.checkout_url or provider.is_mock):
            return sub  # idempotente: mesmo plano, mesmo ciclo, mesmo checkout
        if sub.plan_id == plan["id"] and sub.billing_cycle == cycle and sub.provider == provider.name \
                and sub.provider_subscription_id:
            fill_invoice(db, sub, provider)  # assinatura criada, só faltou a fatura: nunca recria
            db.commit()
            return sub
        if payments.provider_call_in_progress(sub.events):
            raise Conflict("Assinatura em criação. Aguarde alguns segundos e tente novamente.")
        if sub.provider_subscription_id:
            try:
                registry.get_payment().cancel_subscription(sub.provider_subscription_id)
            except Exception:  # checkout abandonado: falha ao cancelar não impede novo checkout
                _event(sub, "cancel_pending_failed")
        elif sub.provider == provider.name and (sub.events or [{}])[-1].get("kind") in ("creating", "create_failed"):
            # tentativa anterior sem resposta conclusiva: procura a assinatura no provedor antes de criar outra
            found = find_lost_subscription(db, sub, provider)  # falha na consulta propaga: nunca cria sem conferir
            if found and found.get("ambiguous"):
                db.commit()
                raise Conflict("Sua assinatura anterior está em revisão. Nossa equipe vai entrar em contato.",
                               code="subscription_review")
            if found and _matches(found, sub) and sub.plan_id == plan["id"] and sub.billing_cycle == cycle:
                _store_created(sub, found)
                _event(sub, "recovered", provider=provider.name)
                db.commit()  # id externo gravado antes da consulta da fatura
                fill_invoice(db, sub, provider)
                db.commit()
                return sub
            if found:
                _drop_orphan(db, sub, provider, found, "replaced")
    customer_id = payments.ensure_customer(db, user, provider, cpf_cnpj)
    if not sub:
        sub = Subscription(user_id=user.id, events=[])
        db.add(sub)
    sub.plan_id, sub.status, sub.provider, sub.billing_cycle = plan["id"], "pending", provider.name, cycle
    sub.monthly_credits, sub.amount_cents, sub.is_test = plan["monthly_credits"], amount, payments.is_test_mode(provider)
    sub.provider_subscription_id = sub.provider_status = sub.checkout_url = sub.pending_plan_id = None
    sub.cancel_at_period_end, sub.canceled_at, sub.current_period_end = False, None, None
    _event(sub, "creating", provider=provider.name, **({"key": key} if key else {}))
    try:
        db.commit()  # registro local ANTES da assinatura no provedor (webhooks localizam pela externalReference)
    except IntegrityError:
        db.rollback()
        raise Conflict("Assinatura em criação. Tente novamente.") from None
    extra = {"customer_id": customer_id, "method": method} if provider.needs_customer else {}
    try:
        data = provider.create_subscription(subscription=sub, plan=plan, payer_email=user.email, amount_cents=amount,
                                            frequency_months=12 if cycle == "annual" else 1, **extra)
    except Exception as exc:
        db.rollback()
        found = None
        if payments.outcome_unknown(exc):
            try:
                found = find_lost_subscription(db, sub, provider)
                if found and found.get("ambiguous"):
                    found = None
                elif found and not _matches(found, sub):
                    _drop_orphan(db, sub, provider, found, "mismatch")
                    found = None
            except Exception:  # consulta indisponível: a próxima tentativa consulta de novo antes de criar
                log.warning("Assinatura %s: resultado da criação incerto e consulta indisponível", sub.id)
                found = None
        if not found:
            _event(sub, "create_failed", provider=provider.name, uncertain=payments.outcome_unknown(exc))
            db.commit()  # segue pendente; nova tentativa consulta o provedor e só então recria o checkout
            raise
        data = found
        _event(sub, "recovered", provider=provider.name)
    _store_created(sub, data)
    _event(sub, "created", plan=plan["id"], cycle=cycle, provider=provider.name, method=method, **({"key": key} if key else {}))
    db.commit()  # id externo gravado ANTES da consulta da fatura: falha nela não perde a assinatura
    fill_invoice(db, sub, provider)
    db.commit()
    return sub


def change_plan(db: Session, user: User, plan_id: str, idem_key: str | None = None) -> Subscription:
    """Agenda a troca de plano para a próxima cobrança (mesmo ciclo). Escolher o plano atual desfaz a troca.
    Idempotency-Key repetida devolve a assinatura sem repetir a chamada ao provedor nem o aviso."""
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id).with_for_update())
    _expire(sub, db)
    key = (idem_key or "")[:100] or None
    if _seen_key(sub, key, ("plan_change_scheduled", "plan_change_canceled")):
        return sub
    if not sub or sub.status not in ("active", "past_due"):
        raise NotFound("Nenhuma assinatura ativa")
    if sub.cancel_at_period_end:
        raise Conflict("Sua assinatura está cancelada e termina no fim do período. Assine novamente depois.")
    target = pricing.get_plan(plan_id)
    keep = target["id"] == sub.plan_id
    if keep and not sub.pending_plan_id:
        raise Conflict("Este já é o seu plano atual")
    if not keep and sub.provider in UPGRADE_PROVIDERS and pricing.plan_charge(target, sub.billing_cycle) > sub.amount_cents:
        raise Conflict("Este plano é um upgrade: ele vale assim que o pagamento da diferença proporcional for confirmado.",
                       code="upgrade_required")
    amount = sub.amount_cents if keep else pricing.plan_charge(target, sub.billing_cycle)
    if sub.provider_subscription_id:
        registry.get_payment().update_subscription_amount(
            sub.provider_subscription_id, amount, f"Plano {target['name']} ({target['monthly_credits']} créditos/mês)")
    old = sub.pending_plan_id
    sub.pending_plan_id = None if keep else target["id"]
    sub.pending_plan_effective_at = None if keep else _aware(sub.current_period_end)
    _event(sub, "plan_change_canceled" if keep else "plan_change_scheduled", plan=target["id"], previous=old,
           **({"key": key} if key else {}))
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
    sub.pending_plan_id = sub.pending_plan_effective_at = None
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
    db.flush()  # a leitura abaixo recarrega do banco: alterações pendentes da sessão são gravadas antes
    sub = db.scalar(select(Subscription).where(Subscription.id == sid).with_for_update().execution_options(populate_existing=True))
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


def _parse_date(v) -> date | None:
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _apply_pending_plan(sub: Subscription, amount, due: date | None = None) -> None:
    """Troca agendada (downgrade): vale na primeira cobrança do próximo ciclo, identificada pela data de vencimento.
    Sem vencimento conhecido (agendamentos antigos/mocks): pelo valor do novo plano."""
    if not sub.pending_plan_id:
        return
    try:
        target = pricing.get_plan(sub.pending_plan_id, include_inactive=True)
        new_amount = pricing.plan_charge(target, sub.billing_cycle)
    except pricing.PricingError:
        return
    eff = _aware(sub.pending_plan_effective_at)
    if eff and due:
        ok = due >= (eff - DUE_TOLERANCE).date()
    else:
        ok = amount is not None and round(float(amount) * 100) == new_amount
    if ok:
        _event(sub, "plan_changed", previous=sub.plan_id, plan=target["id"])
        sub.plan_id, sub.monthly_credits, sub.amount_cents, sub.pending_plan_id, sub.pending_plan_effective_at = \
            target["id"], target["monthly_credits"], new_amount, None, None


def apply_charge(db: Session, info: dict, source: str) -> Payment | None:
    """Cobrança recorrente consultada no provedor → Payment idempotente → créditos uma única vez por ciclo."""
    db.flush()  # a leitura abaixo recarrega do banco: alterações pendentes da sessão são gravadas antes
    sub = db.scalar(select(Subscription).where(Subscription.provider_subscription_id == str(info.get("subscription_id")))
                    .with_for_update().execution_options(populate_existing=True))
    if not sub:
        return None
    key = f"subcharge:{info['id']}"[:100]
    due = _parse_date(info.get("due_date"))
    p = db.scalar(select(Payment).where(Payment.user_id == sub.user_id, Payment.idempotency_key == key).with_for_update()
                  .execution_options(populate_existing=True))
    if not p:
        _apply_pending_plan(sub, info.get("transaction_amount"), due)
        annual = sub.billing_cycle == "annual"
        p = Payment(user_id=sub.user_id, provider=sub.provider, provider_payment_id=str(info["id"])[:64], method="subscription",
                    package_id=sub.plan_id, credits=sub.monthly_credits * (12 if annual else 1), amount_cents=sub.amount_cents,
                    status="pending", idempotency_key=key, is_test=sub.is_test, events=[], subscription_id=sub.id,
                    billing_cycle=sub.billing_cycle, due_date=due)
        try:
            with db.begin_nested():
                db.add(p)
                db.flush()
        except IntegrityError:
            p = db.scalar(select(Payment).where(Payment.user_id == sub.user_id, Payment.idempotency_key == key))
    elif p.status in ("pending", "rejected") and info.get("status") == "approved":
        _reprice_for_pending_plan(db, sub, p, info.get("transaction_amount"), due)
    months = 12 if p.billing_cycle == "annual" else 1
    deleted = bool(info.get("deleted"))
    superseded = _charge_superseded(db, sub, p, months)
    # inadimplência válida: cobrança não excluída, de um ciclo ainda não coberto, numa assinatura não cancelada
    valid = not deleted and not superseded and sub.status != "canceled"
    done = payments.apply_status(db, p, info.get("status") or "pending", info.get("transaction_amount"),
                                 info.get("provider_status"), source, notify_rejected=valid)
    if done == "approved":
        current_end = _aware(sub.current_period_end)
        if p.due_date:  # ancorado no vencimento: pagar com atraso não empurra o ciclo
            new_end = add_months(datetime.combine(p.due_date, time.min, tzinfo=UTC), months)
            sub.current_period_end = max(current_end, new_end) if current_end else new_end
        else:
            sub.current_period_end = add_months(max(current_end or utcnow(), utcnow()), months)
        sub.started_at = sub.started_at or utcnow()
        if sub.status in ("pending", "past_due"):
            sub.status = "active"
        _event(sub, "charge_approved", payment_id=str(p.id))
    elif done == "refunded":
        _undo_cycle(db, sub, p, months)
    elif p.status == "rejected" and not valid:
        if not any(e.get("kind") == "rejection_ignored" for e in p.events or []):  # evento atrasado/excluído: só registra
            payments._event(p, "rejection_ignored", reason="deleted" if deleted else "superseded" if superseded else "canceled",
                            source=source)
            _event(sub, "charge_ignored", payment_id=str(p.id), reason="deleted" if deleted else "superseded"
                   if superseded else "canceled")
    elif done == "rejected" and sub.status == "active":
        sub.status = "past_due"
        _event(sub, "charge_rejected", payment_id=str(p.id))
        notify(db, sub.user_id, "subscription_past_due", "Assinatura com pagamento pendente",
               "Não conseguimos cobrar sua assinatura. Atualize o meio de pagamento.", "/app/creditos",
               dedupe_key=f"subscription_past_due:{p.id}")
    if sub.status == "past_due" and sub.provider_status != "paused" and not _open_delinquency(db, sub):
        sub.status = "active"  # o atraso que gerou o past_due foi pago, superado ou excluído
        _event(sub, "past_due_cleared", payment_id=str(p.id), source=source)
        audit(db, actor_id=None, action="subscription.past_due_cleared", target_type="subscription", target_id=sub.id,
              data={"payment_id": str(p.id), "source": source})
    db.commit()
    return p


def _reprice_for_pending_plan(db: Session, sub: Subscription, p: Payment, amount, due: date | None) -> bool:
    """M10: cobrança registrada ANTES de um downgrade agendado e paga já com o valor do novo plano (o gateway pode
    atualizar cobranças em aberto ao trocar o valor da assinatura). Se ela é a primeira do ciclo em que o downgrade
    vale (mesma regra de _apply_pending_plan) e o valor pago é exatamente o do novo plano, o plano é aplicado e o
    pagamento passa a ter o valor e os créditos do novo plano. Qualquer outro valor segue como divergência (revisão)."""
    if not sub.pending_plan_id or amount is None or round(float(amount) * 100) == p.amount_cents:
        return False
    try:
        target = pricing.get_plan(sub.pending_plan_id, include_inactive=True)
        new_amount = pricing.plan_charge(target, sub.billing_cycle)
    except pricing.PricingError:
        return False
    if round(float(amount) * 100) != new_amount or p.billing_cycle != sub.billing_cycle:
        return False
    previous = (p.package_id, p.amount_cents, p.credits)
    _apply_pending_plan(sub, amount, due)
    if sub.pending_plan_id:  # vencimento anterior ao ciclo do downgrade: não é a cobrança do novo plano
        return False
    p.package_id, p.amount_cents = sub.plan_id, sub.amount_cents
    p.credits = sub.monthly_credits * (12 if p.billing_cycle == "annual" else 1)
    payments._event(p, "repriced", reason="downgrade", previous_plan=previous[0], previous_amount_cents=previous[1],
                    previous_credits=previous[2], amount_cents=p.amount_cents, credits=p.credits)
    audit(db, actor_id=None, action="payment.repriced_downgrade", target_type="payment", target_id=p.id,
          data={"previous_plan": previous[0], "previous_amount_cents": previous[1], "plan": p.package_id,
                "amount_cents": p.amount_cents})
    return True


def _cycle_end(p: Payment, months: int) -> datetime | None:
    return add_months(datetime.combine(p.due_date, time.min, tzinfo=UTC), months) if p.due_date else None


def _undo_cycle(db: Session, sub: Subscription, p: Payment, months: int) -> None:
    """E7 (decisão D3: desfazer o ciclo): estorno ou chargeback de uma cobrança da assinatura retira o período pago
    por ela. O fim do período volta ao maior entre o início desse ciclo e o fim dos ciclos ainda pagos; se já passou,
    a assinatura fica past_due e segue a tolerância normal (o acesso depende da próxima cobrança)."""
    end = _aware(sub.current_period_end)
    start = datetime.combine(p.due_date, time.min, tzinfo=UTC) if p.due_date else (add_months(end, -months) if end else None)
    if end is None or start is None:
        return
    paid_ends = [e for q in db.scalars(select(Payment).where(
        Payment.subscription_id == sub.id, Payment.method == "subscription", Payment.status == "approved", Payment.id != p.id))
        if (e := _cycle_end(q, 12 if q.billing_cycle == "annual" else 1))]
    new_end = max([start, *paid_ends])
    if new_end >= end:
        return  # outro ciclo pago já cobre o período: nada a desfazer
    sub.current_period_end = new_end
    _event(sub, "cycle_reverted", payment_id=str(p.id), previous_end=end.isoformat(), period_end=new_end.isoformat())
    audit(db, actor_id=None, action="subscription.cycle_reverted", target_type="subscription", target_id=sub.id,
          data={"payment_id": str(p.id), "previous_end": end.isoformat(), "period_end": new_end.isoformat()})
    if sub.status == "active" and new_end <= utcnow():
        sub.status = "past_due"
        _event(sub, "charge_reversed", payment_id=str(p.id))
        notify(db, sub.user_id, "subscription_past_due", "Pagamento da assinatura estornado",
               "O pagamento do período atual foi estornado. Regularize para manter seus créditos mensais.", "/app/creditos",
               dedupe_key=f"subscription_past_due:{p.id}:reversed")


def _charge_superseded(db: Session, sub: Subscription, p: Payment, months: int) -> bool:
    """Cobrança de um ciclo já coberto: o período pago vai além do ciclo dela, ou um ciclo igual/posterior já foi pago.
    Uma cobrança assim, se vencida/excluída depois (webhook atrasado, fora de ordem), não é inadimplência."""
    if not p.due_date:
        return False
    covered = add_months(datetime.combine(p.due_date, time.min, tzinfo=UTC), months)
    end = _aware(sub.current_period_end)
    if end and covered <= end + DUE_TOLERANCE:
        return True
    return db.scalar(select(Payment.id).where(
        Payment.subscription_id == sub.id, Payment.method == "subscription", Payment.status == "approved",
        Payment.due_date >= p.due_date, Payment.id != p.id).limit(1)) is not None


def _open_delinquency(db: Session, sub: Subscription) -> bool:
    """Existe cobrança vencida válida (não excluída, não superada) ou estornada sem ciclo pago que a cubra (E7)?"""
    db.flush()
    for q in db.scalars(select(Payment).where(Payment.subscription_id == sub.id, Payment.method == "subscription",
                                              Payment.status.in_(("rejected", "refunded")))):
        months = 12 if q.billing_cycle == "annual" else 1
        if q.status == "refunded":
            end = _aware(sub.current_period_end)
            if end is not None and end <= utcnow():
                return True  # período desfeito pelo estorno e ainda não pago de novo
            continue
        if not any(e.get("kind") == "rejection_ignored" for e in q.events or []) and not _charge_superseded(db, sub, q, months):
            return True
    return False


def grant_due(db: Session, user_id=None) -> int:
    """Libera os ciclos mensais já vencidos de planos anuais pagos (idempotente). Não faz commit."""
    q = select(Payment).where(Payment.method == "subscription", Payment.billing_cycle == "annual", Payment.status == "approved",
                              Payment.approved_at >= utcnow() - timedelta(days=400))
    if user_id is not None:
        q = q.where(Payment.user_id == user_id)
    n = 0
    for p in db.scalars(q).all():
        n += payments.grant_subscription_cycles(db, p)
    cq = select(SubscriptionChange).where(SubscriptionChange.status == "applied", SubscriptionChange.monthly_credit_diff > 0,
                                          SubscriptionChange.billing_cycle == "annual",
                                          SubscriptionChange.created_at >= utcnow() - timedelta(days=400))
    if user_id is not None:
        cq = cq.where(SubscriptionChange.user_id == user_id)
    for ch in db.scalars(cq).all():
        n += grant_upgrade_cycles(db, ch)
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
        eff = _aware(sub.pending_plan_effective_at) or end
        pending = {"id": sub.pending_plan_id, "name": pricing.plan_name(sub.pending_plan_id),
                   "effective_at": eff.isoformat() if eff else None}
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
            "pending_upgrade": _pending_upgrade(db, sub) if db is not None else None,
            "after_end_policy": after_end_policy_text()}



# ---------- Upgrade com cobrança proporcional ----------
def _guard_upgrade(sub: Subscription | None) -> Subscription:
    if not sub or sub.status not in ("active", "past_due") or not sub.current_period_end:
        raise NotFound("Nenhuma assinatura ativa")
    if sub.cancel_at_period_end:
        raise Conflict("Sua assinatura está cancelada e termina no fim do período. Assine novamente depois.")
    if utcnow() > _aware(sub.current_period_end):
        raise Conflict("Regularize o pagamento da assinatura antes de fazer upgrade.", code="payment_overdue")
    if sub.provider not in UPGRADE_PROVIDERS:
        raise Conflict("Upgrade imediato indisponível para este meio de pagamento. Use a troca de plano.")
    return sub


def _annual_payment(db: Session, sub: Subscription) -> Payment | None:
    return db.scalar(select(Payment).where(Payment.subscription_id == sub.id, Payment.method == "subscription",
                                           Payment.billing_cycle == "annual", Payment.status == "approved")
                     .order_by(Payment.approved_at.desc()))


def upgrade_terms(db: Session, sub: Subscription, target: dict) -> dict:
    """Diferença proporcional (centavos) e créditos do upgrade. O período já pago não é alterado."""
    if target["id"] == sub.plan_id:
        raise Conflict("Este já é o seu plano atual")
    annual = sub.billing_cycle == "annual"
    new_amount = pricing.plan_charge(target, sub.billing_cycle)
    if new_amount <= sub.amount_cents:
        raise Conflict("Este plano não é um upgrade. Use a troca de plano: ela vale na próxima cobrança.", code="not_upgrade")
    end, now = _aware(sub.current_period_end), utcnow()
    start = add_months(end, -12 if annual else -1)
    total = max(1, (end - start).days)
    left = (end - now).days
    if left < 1:
        raise Conflict("Sua assinatura renova em menos de 1 dia. Faça o upgrade depois da renovação.", code="renewal_too_close")
    diff = round((new_amount - sub.amount_cents) * left / total)
    amount = max(diff, pricing.value("UPGRADE_MIN_CHARGE_CENTS"))
    mdiff = max(0, int(target["monthly_credits"]) - sub.monthly_credits)
    schedule: list[str] = []
    credits_now = mdiff * left // total
    if annual:
        ap = _annual_payment(db, sub)
        if ap and ap.approved_at:  # liberações mensais do anual: mês corrente proporcional + diferença nas próximas
            rel = [add_months(_aware(ap.approved_at), k) for k in range(13)]
            cur = max((r for r in rel if r <= now), default=rel[0])
            nxt = min((r for r in rel if r > now), default=end)
            credits_now = mdiff * max(0, (nxt - now).days) // max(1, (nxt - cur).days)
            schedule = [r.isoformat() for r in rel[1:12] if now < r < end]
        else:
            credits_now = mdiff * min(left, 30) // 30
    return {"plan_id": target["id"], "plan_name": target["name"], "billing_cycle": sub.billing_cycle,
            "amount_cents": amount, "price_label": pricing.brl(amount), "prorated_cents": diff,
            "minimum_applied": amount > diff, "days_left": left, "days_total": total,
            "credits_now": credits_now, "monthly_credit_diff": mdiff, "schedule": schedule,
            "next_amount_cents": new_amount, "next_price_label": pricing.brl(new_amount),
            "to_monthly_credits": int(target["monthly_credits"]), "period_end": end.isoformat()}


def upgrade_quote(db: Session, user: User, plan_id: str) -> dict:
    sub = _guard_upgrade(current(db, user))
    return upgrade_terms(db, sub, pricing.get_plan(plan_id))


def _pending_change(db: Session, sub: Subscription) -> SubscriptionChange | None:
    return db.scalar(select(SubscriptionChange).where(SubscriptionChange.subscription_id == sub.id,
                                                      SubscriptionChange.status == "pending")
                     .order_by(SubscriptionChange.created_at.desc()))


def _pending_upgrade(db: Session, sub: Subscription) -> dict | None:
    ch = _pending_change(db, sub)
    p = db.get(Payment, ch.payment_id) if ch else None
    if not ch or not p or p.status != "pending":
        return None
    return {"plan_id": ch.to_plan_id, "plan_name": pricing.plan_name(ch.to_plan_id), "amount_cents": ch.amount_cents,
            "price_label": pricing.brl(ch.amount_cents), "payment_id": str(p.id), "checkout_url": p.checkout_url,
            "pix_qr_code": p.pix_qr_code, "pix_qr_code_base64": p.pix_qr_code_base64, "bank_slip_url": p.bank_slip_url,
            "credits_now": ch.credits_now}


def _uncertain_upgrade(db: Session, sub: Subscription, provider) -> tuple | None:
    """Última tentativa de upgrade cuja criação ficou sem resposta conclusiva (a cobrança PODE existir no provedor)."""
    ch = db.scalar(select(SubscriptionChange).where(SubscriptionChange.subscription_id == sub.id)
                   .order_by(SubscriptionChange.created_at.desc()).limit(1))
    p = db.get(Payment, ch.payment_id) if ch else None
    if not ch or not p or ch.status != "canceled" or p.status != "rejected" or p.provider_payment_id \
            or p.provider != provider.name or p.reconcile_state is not None:
        return None
    last = (p.events or [{}])[-1]
    if last.get("kind") != "create_failed" or not last.get("uncertain"):
        return None
    return ch, p


def _resume_uncertain_upgrade(db: Session, sub: Subscription, provider, target: dict) -> tuple | None:
    """P10: antes de criar outra cobrança, procura a da tentativa incerta anterior (externalReference = id do pagamento).
    Encontrada: reabre a MESMA operação (nunca cria uma segunda cobrança pagável). Consulta falhou: propaga (nunca cria
    sem conferir). Não encontrada: a tentativa anterior não criou cobrança e segue encerrada."""
    prev = _uncertain_upgrade(db, sub, provider)
    if not prev:
        return None
    ch, p = prev
    found = payments.find_lost_charge(db, p, provider)
    if found and found.get("mismatch"):
        db.commit()
        raise Conflict("Encontramos uma cobrança de upgrade anterior diferente e ela será revisada pela nossa equipe.",
                       code="upgrade_review")
    if not found:
        return None  # segue na reconciliação (busca do provedor pode atrasar); a nova tentativa vira a mais recente
    payments.store_checkout(p, found, provider.name, "recovered")
    p.status, ch.status = "pending", "pending"
    payments._event(p, "reopened", source="upgrade_retry")
    ch.events = [*(ch.events or []), {"ts": utcnow().isoformat(), "kind": "reopened"}][-50:]
    _event(sub, "upgrade_recovered", plan=ch.to_plan_id, payment_id=str(p.id))
    db.commit()  # id externo gravado antes de qualquer consulta complementar
    payments.fill_extras(db, p, provider)
    db.commit()
    if ch.to_plan_id != target["id"]:
        raise Conflict("Já existe um upgrade aguardando pagamento. Conclua o pagamento ou aguarde o vencimento.",
                       code="upgrade_pending")
    return ch, p


def start_upgrade(db: Session, user: User, plan_id: str, method: str = "pix", cpf_cnpj: str | None = None,
                  idem_key: str | None = None) -> tuple:
    """Cria a cobrança avulsa da diferença. Nada muda na assinatura até o pagamento ser confirmado pelo provedor.
    Idempotente: a mesma chave devolve a mesma operação; uma tentativa anterior incerta é procurada no provedor antes
    de qualquer nova cobrança; o banco garante no máximo um upgrade pendente por assinatura."""
    target = pricing.get_plan(plan_id)
    provider = registry.get_payment()
    payments.ensure_live(provider)
    if method == "boleto" and provider.name != "asaas":
        raise UserInputError("Boleto indisponível neste meio de pagamento")
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id).with_for_update())
    _expire(sub, db)
    key, same = (idem_key or "")[:100] or None, None
    if sub and key:
        same = db.scalar(select(SubscriptionChange).where(SubscriptionChange.subscription_id == sub.id,
                                                         SubscriptionChange.idempotency_key == key))
        if same and same.to_plan_id != target["id"]:
            raise Conflict("Chave de idempotência já usada em outro upgrade.", code="idempotency_conflict")
        if same and same.status != "canceled":
            return same, db.get(Payment, same.payment_id)  # mesma requisição repetida: mesma operação
    _guard_upgrade(sub)
    if sub.provider != provider.name:
        raise Conflict("Upgrade indisponível: a assinatura foi feita em outro meio de pagamento.")
    pending = _pending_change(db, sub)
    if pending:
        pp = db.get(Payment, pending.payment_id)
        if pp and pp.status == "pending":
            if payments.provider_call_in_progress(pp.events):
                raise Conflict("Sua cobrança está sendo criada. Aguarde alguns segundos e tente novamente.")
            if pending.to_plan_id == target["id"] and (pp.checkout_url or pp.pix_qr_code or provider.is_mock):
                return pending, pp  # idempotente: mesmo upgrade, mesma cobrança
            raise Conflict("Já existe um upgrade aguardando pagamento. Conclua o pagamento ou aguarde o vencimento.",
                           code="upgrade_pending")
        pending.status = "canceled"
        db.flush()  # índice único de pendente: a anterior sai de 'pending' antes da nova entrar
    else:
        resumed = _resume_uncertain_upgrade(db, sub, provider, target)
        if resumed:
            return resumed
    t = upgrade_terms(db, sub, target)
    if same is not None:  # a mesma chave numa operação encerrada sem cobrança: a chave passa para a nova tentativa
        same.idempotency_key = None
        db.flush()
    n = db.scalar(select(func.count()).select_from(SubscriptionChange).where(SubscriptionChange.subscription_id == sub.id)) or 0
    customer_id = payments.ensure_customer(db, user, provider, cpf_cnpj)
    p = Payment(user_id=user.id, provider=provider.name, method="upgrade", package_id=target["id"], credits=t["credits_now"],
                amount_cents=t["amount_cents"], status="pending", idempotency_key=f"upgrade:{sub.id}:{n}"[:100],
                is_test=payments.is_test_mode(provider), events=[], subscription_id=sub.id, billing_cycle=sub.billing_cycle)
    db.add(p)
    try:
        db.flush()
        ch = SubscriptionChange(subscription_id=sub.id, user_id=user.id, kind="upgrade", from_plan_id=sub.plan_id,
                                to_plan_id=target["id"], billing_cycle=sub.billing_cycle, from_amount_cents=sub.amount_cents,
                                from_monthly_credits=sub.monthly_credits, to_amount_cents=t["next_amount_cents"],
                                to_monthly_credits=t["to_monthly_credits"], amount_cents=t["amount_cents"],
                                credits_now=t["credits_now"], monthly_credit_diff=t["monthly_credit_diff"],
                                schedule=t["schedule"], period_end=_aware(sub.current_period_end), payment_id=p.id,
                                status="pending", events=[], idempotency_key=key)
        db.add(ch)
        payments._event(p, "creating", provider=provider.name, billing=payments.BILLING.get(method))
        db.commit()  # registro local ANTES da cobrança: o webhook sempre encontra o pagamento (externalReference)
    except IntegrityError:
        db.rollback()
        raise Conflict("Upgrade em criação. Tente novamente.") from None
    extra = {"customer_id": customer_id, "method": method} if provider.needs_customer else {}
    item = {"name": f"Upgrade para o plano {target['name']}", "credits": t["credits_now"]}
    try:
        data = provider.create_checkout(payment=p, package=item, payer_email=user.email, **extra)
    except Exception as exc:
        db.rollback()
        if not payments._recover_after_failure(db, p, provider, exc):
            p.status, ch.status = "rejected", "canceled"
            payments._event(p, "create_failed", provider=provider.name, uncertain=payments.outcome_unknown(exc))
            db.commit()
            raise
        data = None
    if data is not None:
        payments.store_checkout(p, data, provider.name, billing=payments.BILLING.get(method))
    _event(sub, "upgrade_requested", plan=target["id"], payment_id=str(p.id), amount_cents=t["amount_cents"])
    db.commit()  # id externo gravado ANTES das consultas complementares (QR Code)
    payments.fill_extras(db, p, provider)
    db.commit()
    return ch, p


def _sync_change(db: Session, ch: SubscriptionChange, sub: Subscription) -> None:
    """Valor das próximas cobranças no provedor. Falha não desfaz o upgrade pago: fica pendente para nova tentativa."""
    amount = ch.to_amount_cents if ch.status == "applied" else ch.from_amount_cents
    plan_id = ch.to_plan_id if ch.status == "applied" else ch.from_plan_id
    if not sub.provider_subscription_id:
        ch.provider_synced = True
        return
    try:
        registry.get_payment().update_subscription_amount(
            sub.provider_subscription_id, amount, f"Plano {pricing.plan_name(plan_id)} ({sub.monthly_credits} créditos/mês)")
        ch.provider_synced = True
        ch.events = [*(ch.events or []), {"ts": utcnow().isoformat(), "kind": "provider_synced", "amount_cents": amount}]
    except Exception as e:  # noqa: BLE001 - nova tentativa em sync_pending_changes
        ch.provider_synced = False
        ch.events = [*(ch.events or []), {"ts": utcnow().isoformat(), "kind": "provider_sync_failed"}][-50:]
        log.error("Upgrade %s: falha ao atualizar o valor da assinatura no provedor (%s)", ch.id, type(e).__name__)


def grant_upgrade_cycles(db: Session, ch: SubscriptionChange) -> int:
    """Plano anual: diferença de créditos mensais nas liberações futuras já vencidas (uma única vez cada)."""
    if ch.status != "applied" or ch.monthly_credit_diff <= 0:
        return 0
    from app.models import CreditTransaction

    now, total = utcnow(), 0
    p = db.get(Payment, ch.payment_id)
    for i, iso in enumerate(ch.schedule or [], start=1):
        if _aware(datetime.fromisoformat(iso)) > now:
            break
        key = f"upgrade:{ch.id}:cycle:{i}"
        if db.scalar(select(CreditTransaction.id).where(CreditTransaction.idempotency_key == key)):
            continue
        credits.add_credits(db, user_id=ch.user_id, amount=ch.monthly_credit_diff, key=key, type_="subscription",
                            source="subscription", description=f"Upgrade {pricing.plan_name(ch.to_plan_id)}: "
                            f"{ch.monthly_credit_diff} créditos do mês", subscription_id=ch.subscription_id, cycle_key=key,
                            payment_id=ch.payment_id, is_test=bool(p and p.is_test))
        total += ch.monthly_credit_diff
    return total


def _apply_upgrade(db: Session, ch: SubscriptionChange, p: Payment) -> bool:
    sub = db.scalar(select(Subscription).where(Subscription.id == ch.subscription_id).with_for_update())
    end, now = _aware(sub.current_period_end), utcnow()
    ok = (ch.status == "pending" and sub.status in ("active", "past_due") and not sub.cancel_at_period_end
          and sub.plan_id == ch.from_plan_id and sub.billing_cycle == ch.billing_cycle and end is not None
          and abs((end - _aware(ch.period_end)).total_seconds()) < 120 and now < end)
    if not ok:  # assinatura mudou (cancelada, renovada, outro plano): não aplica; valor deve ser devolvido
        ch.status = "stale"
        ch.events = [*(ch.events or []), {"ts": now.isoformat(), "kind": "stale", "sub_status": sub.status}]
        audit(db, actor_id=None, action="subscription.upgrade_stale", target_type="payment", target_id=p.id,
              data={"change_id": str(ch.id), "amount_cents": ch.amount_cents, "action": "estornar o valor ao cliente"})
        notify(db, sub.user_id, "subscription_upgrade_failed", "Upgrade não aplicado",
               "Sua assinatura mudou antes da confirmação do pagamento, por isso o upgrade não foi aplicado. "
               "O valor pago será devolvido.", "/app/creditos", dedupe_key=f"upgrade_stale:{ch.id}")
        # D4: pagamento de um upgrade que não pode mais ser aplicado (duplicado ou fora do ciclo): devolução total
        payments.refund_duplicate(db, p, f"upgrade {ch.id} não aplicado")
        return False
    sub.plan_id, sub.monthly_credits, sub.amount_cents = ch.to_plan_id, ch.to_monthly_credits, ch.to_amount_cents
    sub.pending_plan_id = sub.pending_plan_effective_at = None
    ch.status, ch.applied_at = "applied", now
    if ch.credits_now > 0:
        credits.add_credits(db, user_id=sub.user_id, amount=ch.credits_now, key=f"payment:{p.id}:credit", type_="subscription",
                            source="subscription", description=f"Upgrade {pricing.plan_name(ch.to_plan_id)}: "
                            f"{ch.credits_now} créditos proporcionais", subscription_id=sub.id,
                            cycle_key=f"upgrade:{ch.id}:0", payment_id=p.id, is_test=p.is_test)
    grant_upgrade_cycles(db, ch)
    _event(sub, "upgraded", previous=ch.from_plan_id, plan=ch.to_plan_id, payment_id=str(p.id))
    _sync_change(db, ch, sub)
    notify(db, sub.user_id, "subscription_upgraded", "Upgrade confirmado",
           f"Plano {pricing.plan_name(ch.to_plan_id)} ativo agora." + (f" {ch.credits_now} créditos somados ao saldo."
                                                                       if ch.credits_now else ""),
           "/app/creditos", dedupe_key=f"subscription_upgraded:{ch.id}")
    return True


def _revert_upgrade(db: Session, ch: SubscriptionChange) -> None:
    sub = db.scalar(select(Subscription).where(Subscription.id == ch.subscription_id).with_for_update())
    ch.status = "reverted"
    if sub.plan_id == ch.to_plan_id:
        sub.plan_id, sub.monthly_credits, sub.amount_cents = ch.from_plan_id, ch.from_monthly_credits, ch.from_amount_cents
        _event(sub, "upgrade_reverted", plan=ch.from_plan_id)
        _sync_change(db, ch, sub)
    else:
        ch.provider_synced = True


def discard_duplicate_upgrade_charge(db: Session, p: Payment, provider) -> bool:
    """P10: cobrança de upgrade recuperada (resposta perdida) de uma operação já substituída por outra (pendente ou
    aplicada) e AINDA NÃO PAGA: é removida no gateway para não haver duas cobranças pagáveis. Não faz commit.
    Falha na remoção: segue pendente (se for paga, o upgrade fica stale e o valor é devolvido)."""
    if p.method != "upgrade" or p.status != "pending" or not p.provider_payment_id:
        return False
    ch = db.scalar(select(SubscriptionChange).where(SubscriptionChange.payment_id == p.id))
    if ch is None or ch.status == "pending":
        return False
    newer = db.scalar(select(SubscriptionChange.id).where(
        SubscriptionChange.subscription_id == ch.subscription_id, SubscriptionChange.id != ch.id,
        SubscriptionChange.status.in_(("pending", "applied")), SubscriptionChange.created_at >= ch.created_at).limit(1))
    if newer is None:
        return False
    try:
        info = provider.get_payment(p.provider_payment_id)
        if info.get("status") != "pending":
            return False  # já paga/vencida: segue o fluxo normal (paga → stale → devolução)
        if not provider.delete_payment(p.provider_payment_id):
            return False
    except Exception as e:  # noqa: BLE001
        log.warning("Upgrade %s: cobrança duplicada não removida (%s)", ch.id, payments.safe_error(e))
        return False
    p.status = "rejected"
    payments._event(p, "deleted_duplicate", replaced_by=str(newer))
    audit(db, actor_id=None, action="payment.duplicate_deleted", target_type="payment", target_id=p.id,
          data={"change_id": str(ch.id), "replaced_by": str(newer), "provider_payment_id": p.provider_payment_id})
    return True


def apply_upgrade_status(db: Session, p: Payment, new: str) -> str | None:
    """Transições do pagamento do upgrade (chamado por payments.apply_status). Não faz commit."""
    from app.services.payments import reverse_granted_credits

    ch = db.scalar(select(SubscriptionChange).where(SubscriptionChange.payment_id == p.id).with_for_update())
    if new == "approved" and p.status == "refunded":
        # E6: estorno do upgrade negado ou chargeback revertido. O upgrade já foi desfeito: reaplicar no meio de outro
        # ciclo não é seguro sem análise — o pagamento volta a valer e vai para a fila manual (sem créditos automáticos).
        p.status = "approved"
        payments._event(p, "reapproved_after_refund")
        payments.to_manual(db, Payment, p, "upgrade pago novamente após estorno: reaplicar ou devolver")
        return "approved"
    if new == "approved" and p.status in ("pending", "rejected"):
        p.status, p.approved_at = "approved", utcnow()
        if ch:
            _apply_upgrade(db, ch, p)
        return "approved"
    if new == "rejected" and p.status == "pending":
        p.status = "rejected"
        if ch and ch.status == "pending":
            ch.status = "canceled"
        notify(db, p.user_id, "payment_rejected", "Pagamento do upgrade não concluído",
               "Seu plano continua o mesmo. Você pode tentar o upgrade novamente.", "/app/creditos",
               dedupe_key=f"payment_rejected:{p.id}")
        return "rejected"
    if new == "refunded" and p.status == "approved":
        p.status = "refunded"
        if ch and ch.status == "applied":
            _revert_upgrade(db, ch)
        reverse_granted_credits(db, p)
        notify(db, p.user_id, "payment_refunded", "Pagamento do upgrade estornado",
               "O plano anterior foi restabelecido e os créditos do upgrade foram removidos.", "/app/creditos",
               dedupe_key=f"payment_refunded:{p.id}")
        return "refunded"
    return None


def sync_pending_changes(db: Session) -> int:
    """Nova tentativa de atualizar o valor das próximas cobranças no provedor após falha. Não faz commit."""
    n = 0
    for ch in db.scalars(select(SubscriptionChange).where(SubscriptionChange.provider_synced.is_(False),
                                                          SubscriptionChange.status.in_(("applied", "reverted"))).limit(100)):
        sub = db.get(Subscription, ch.subscription_id)
        if sub:
            _sync_change(db, ch, sub)
            n += ch.provider_synced
    return n


def notify_overdue(db: Session) -> int:
    """Avisos de vencimento: no atraso, a 1 dia do bloqueio e no bloqueio (uma vez por período). Não faz commit."""
    now, n = utcnow(), 0
    grace = timedelta(days=pricing.value("SUBSCRIPTION_GRACE_DAYS"))
    q = select(Subscription).where(Subscription.status.in_(("active", "past_due")), Subscription.cancel_at_period_end.is_(False),
                                   Subscription.current_period_end.is_not(None), Subscription.current_period_end < now)
    for sub in db.scalars(q):
        end = _aware(sub.current_period_end)
        tag = end.date().isoformat()
        if now > end + grace:
            kind, title, body = "blocked", "Novas gerações bloqueadas", \
                "O pagamento da assinatura segue pendente. Seus projetos continuam disponíveis; regularize para voltar a gerar."
        elif now > end + grace - timedelta(days=1):
            kind, title, body = "last_day", "Último dia de tolerância", \
                "Regularize o pagamento da assinatura para não bloquear novas gerações."
        else:
            kind, title, body = "overdue", "Pagamento da assinatura pendente", \
                f"Seu acesso segue normal por até {grace.days} dias após o vencimento."
        notify(db, sub.user_id, "subscription_past_due", title, body, "/app/creditos",
               dedupe_key=f"subscription_overdue:{sub.id}:{tag}:{kind}")
        n += 1
    return n


RENEWAL_WINDOW = timedelta(days=3)
RECONCILE_CHARGE_DAYS = 60


def _lock_sub(db: Session, sid, *conds) -> Subscription | None:
    """Trava a assinatura e RECARREGA do banco (nunca usa cópia antiga da sessão); ocupada → None (próxima rodada)."""
    return db.scalar(select(Subscription).where(Subscription.id == sid, *conds)
                     .with_for_update(skip_locked=True).execution_options(populate_existing=True))


def reconcile(db: Session, limit: int = 200, deadline: float | None = None) -> dict:
    """Reconciliação periódica das assinaturas (SÓ consulta o provedor; nunca cria assinatura ou cobrança):
    1) criação cuja resposta se perdeu: adota a assinatura ATIVA desta tentativa ou cancela a órfã divergente;
    2) cobranças pagas/vencidas/estornadas cujo webhook se perdeu: aplicadas pelo mesmo caminho do webhook (apply_charge).
    Cada assinatura é processada com trava de linha, dados recarregados e condições conferidas de novo sob a trava."""
    provider = registry.get_payment()
    out = {"checked": 0, "recovered": 0, "orphans_canceled": 0, "charges_applied": 0, "errors": 0}
    if provider.is_mock or not provider.configured():
        return out

    def lost_conds():
        return (Subscription.provider == provider.name, Subscription.status == "pending",
                Subscription.provider_subscription_id.is_(None), Subscription.updated_at < utcnow() - payments.RECONCILE_MIN_AGE,
                payments.reconcile_due(Subscription, utcnow()))

    def due_conds():
        return (Subscription.provider == provider.name, Subscription.provider_subscription_id.is_not(None),
                payments.reconcile_due(Subscription, utcnow()),
                Subscription.status.in_(("pending", "active", "past_due")),
                or_(Subscription.status != "active", Subscription.current_period_end.is_(None),
                    Subscription.current_period_end < utcnow() + RENEWAL_WINDOW))

    def expired() -> bool:
        if deadline is not None and _time.monotonic() > deadline:
            out["stopped"] = True
            return True
        return False

    lost = list(db.scalars(select(Subscription.id).where(*lost_conds()).order_by(Subscription.next_reconcile_at.is_not(None), Subscription.next_reconcile_at,
                                                                 Subscription.updated_at).limit(limit)))
    db.rollback()
    for sid in lost:
        if expired():
            return out
        try:
            sub = _lock_sub(db, sid, *lost_conds())
            if sub is None:
                db.rollback()
                continue
            if (sub.events or [{}])[-1].get("kind") not in ("creating", "create_failed"):
                payments.schedule_retry(db, Subscription, sub, manual_after=None)  # nada a consultar agora: espaça
                db.commit()
                continue
            out["checked"] += 1
            found = find_lost_subscription(db, sub, provider)
            outcome = "retry"
            if found and found.get("ambiguous"):
                outcome = "manual"  # registrado para revisão manual; nada é adotado nem cancelado
            elif found and _matches(found, sub):
                _store_created(sub, found)
                _event(sub, "recovered", provider=provider.name, source="reconcile")
                out["recovered"] += 1
                outcome = "done"
            elif found:
                _drop_orphan(db, sub, provider, found, "mismatch")
                out["orphans_canceled"] += 1
            db.commit()
            if outcome == "manual":
                payments.to_manual(db, Subscription, sub, "mais de uma assinatura possível no provedor")
            elif outcome == "done":
                payments.reset_reconcile(db, Subscription, sub)
            elif payments.schedule_retry(db, Subscription, sub, reason="assinatura não encontrada") == "manual":
                outcome = "manual"
            out["manual"] = out.get("manual", 0) + (outcome == "manual")
            db.commit()
        except (ProviderError, ProviderNotConfigured) as e:
            db.rollback()
            out["errors"] += 1
            log.warning("Reconciliação da assinatura %s adiada: %s", sid, e.message)
        except Exception as e:  # noqa: BLE001 — P12: erro inesperado numa assinatura não derruba a rodada
            db.rollback()
            if payments.reconcile_fatal(e):
                raise
            out["errors"] += 1
            log.error("Reconciliação da assinatura %s falhou: %s", sid, payments.safe_error(e))
            payments.retry_after_error(db, Subscription, sid, e)

    due = list(db.scalars(select(Subscription.id).where(*due_conds()).order_by(Subscription.next_reconcile_at.is_not(None), Subscription.next_reconcile_at,
                                                                 Subscription.updated_at).limit(limit)))
    db.rollback()
    since = (utcnow() - timedelta(days=RECONCILE_CHARGE_DAYS)).date()
    for sid in due:
        if expired():
            return out
        try:
            sub = _lock_sub(db, sid, *due_conds())
            if sub is None:
                db.rollback()
                continue
            out["checked"] += 1
            psid, uid = sub.provider_subscription_id, sub.user_id
            charges = provider.list_subscription_charges(psid)
            # pagas/estornadas antes das vencidas, cada grupo por vencimento: o resultado não depende da ordem da API e
            # um atraso já superado por um ciclo pago no mesmo lote não gera past_due nem aviso
            charges = sorted(charges, key=lambda c: (c.get("status") == "rejected", str(c.get("due_date") or ""), str(c.get("id"))))
            for c in charges:
                if c.get("status") == "pending":
                    continue
                d = _parse_date(c.get("due_date"))
                if d and d < since:
                    continue
                local = db.scalar(select(Payment).where(Payment.user_id == uid,
                                                        Payment.idempotency_key == f"subcharge:{c['id']}"[:100])
                                  .execution_options(populate_existing=True))
                pending_ignore = c.get("deleted") and local is not None and local.status == "rejected" and not any(
                    e.get("kind") == "rejection_ignored" for e in local.events or [])
                if local is not None and ((local.status == c["status"] and not pending_ignore) or payments.needs_review(local)):
                    continue
                if apply_charge(db, c, "reconcile") is not None:  # trava e recarrega a assinatura de novo
                    out["charges_applied"] += 1
            db.commit()
            sub = db.get(Subscription, sid, populate_existing=True)
            if sub is not None and sub.status == "pending":
                # checkout abandonado: consulta cada vez mais espaçada; após a janela da reconciliação, encerra
                # (o webhook continua valendo se o cliente pagar depois)
                if _aware(sub.created_at) < utcnow() - payments.RECONCILE_MAX_AGE:
                    payments._set_reconcile(db, Subscription, sub.id, reconcile_state="done")
                    audit(db, actor_id=None, action="subscription.reconcile_done", target_type="subscription",
                          target_id=sub.id, data={"reason": "checkout abandonado"})
                else:
                    payments.schedule_retry(db, Subscription, sub, manual_after=None)
            elif sub is not None:
                payments.reset_reconcile(db, Subscription, sub)
            db.commit()
        except (ProviderError, ProviderNotConfigured) as e:
            db.rollback()
            out["errors"] += 1
            log.warning("Reconciliação das cobranças da assinatura %s adiada: %s", sid, e.message)
        except Exception as e:  # noqa: BLE001 — P12: erro inesperado numa assinatura não derruba a rodada
            db.rollback()
            if payments.reconcile_fatal(e):
                raise
            out["errors"] += 1
            log.error("Reconciliação das cobranças da assinatura %s falhou: %s", sid, payments.safe_error(e))
            payments.retry_after_error(db, Subscription, sid, e)

    # 3) assinaturas órfãs: criadas no gateway numa tentativa incerta mas não registradas (busca atrasada, resposta perdida)
    window = utcnow() - ORPHAN_WINDOW
    rows = db.execute(select(Subscription.id, Subscription.events).where(
        Subscription.provider == provider.name, Subscription.provider_subscription_id.is_not(None),
        Subscription.updated_at > window).order_by(Subscription.updated_at.desc())).all()
    db.rollback()
    for sid in [r.id for r in rows if _orphan_scan_due(r.events, utcnow())][:limit]:
        if expired():
            return out
        try:
            sub = _lock_sub(db, sid, Subscription.provider_subscription_id.is_not(None))
            if sub is None or not _orphan_scan_due(sub.events, utcnow()):
                db.rollback()
                continue
            _scan_orphans(db, sub, provider, out)
            db.commit()
        except (ProviderError, ProviderNotConfigured) as e:
            db.rollback()
            out["errors"] += 1
            log.warning("Varredura de assinaturas órfãs de %s adiada: %s", sid, e.message)
        except Exception as e:  # noqa: BLE001 — P12: erro inesperado numa assinatura não derruba a rodada
            db.rollback()
            if payments.reconcile_fatal(e):
                raise
            out["errors"] += 1
            log.error("Varredura de assinaturas órfãs de %s falhou: %s", sid, payments.safe_error(e))
    return out


ORPHAN_TRIGGERS = ("create_failed", "recovered", "id_mismatch", "orphan_suspected", "cancel_unconfirmed")
ORPHAN_WINDOW = timedelta(days=60)
ORPHAN_SETTLE = timedelta(minutes=30)  # espera a criação assentar (e a busca do gateway alcançar) entre varreduras
ORPHAN_CHECKS = 3                       # varreduras sem nada novo após o último sinal: encerra
ORPHAN_CANCEL_ATTEMPTS = 3              # cancelamentos não confirmados da mesma assinatura → revisão manual


def _ts(e: dict) -> datetime | None:
    try:
        return _aware(datetime.fromisoformat(e["ts"]))
    except (KeyError, TypeError, ValueError):
        return None


def _orphan_scan_due(events: list | None, now: datetime) -> bool:
    """Há sinal de possível órfã (criação incerta, recuperação, id divergente, cobrança de assinatura desconhecida)
    nos últimos 60 dias, a última atividade tem mais de 30 min e ainda não houve 3 varreduras depois do sinal."""
    evs = events or []
    last = None
    for i, e in enumerate(evs):
        if e.get("kind") in ORPHAN_TRIGGERS and e.get("uncertain", True) and (_ts(e) or now) > now - ORPHAN_WINDOW:
            last = i
    if last is None:
        return False
    after = evs[last + 1:]
    if sum(1 for e in after if e.get("kind") == "orphans_checked") >= ORPHAN_CHECKS:
        return False
    newest = max((_ts(e) for e in evs[last:] if _ts(e)), default=None)
    return newest is None or newest < now - ORPHAN_SETTLE


def _orphan_since(events: list | None, now: datetime) -> date | None:
    """Início das tentativas de criação recentes (1 dia de folga para fuso): só órfãs criadas a partir daqui
    podem ser canceladas automaticamente."""
    starts = [_ts(e) for e in events or [] if e.get("kind") == "creating" and _ts(e) and _ts(e) > now - ORPHAN_WINDOW]
    return (min(starts) - timedelta(days=1)).date() if starts else None


def _review_orphan(db: Session, sub: Subscription, psid: str, reason: str, out: dict) -> None:
    if not any(e.get("kind") == "needs_review" and psid in (e.get("ids") or []) for e in sub.events or []):
        _event(sub, "needs_review", ids=[psid], reason=reason)
        audit(db, actor_id=None, action="subscription.orphan_review", target_type="subscription", target_id=sub.id,
              data={"provider_subscription_id": psid, "reason": reason,
                    "action": "revisar: estornar/creditar ou cancelar manualmente"})
        log.error("Assinatura %s: assinatura %s no gateway não registrada (%s) — revisão manual", sub.id, psid, reason)
    out["orphans_review"] = out.get("orphans_review", 0) + 1


def _registered_paid(db: Session, sub: Subscription) -> bool:
    """A assinatura registrada está em vigor e tem cobrança paga (o cliente já está coberto por ela)."""
    return sub.status in ("active", "past_due") and db.scalar(select(Payment.id).where(
        Payment.subscription_id == sub.id, Payment.method == "subscription", Payment.status == "approved").limit(1)) is not None


def _refund_paid_orphan(db: Session, sub: Subscription, provider, psid: str, charges: list[dict], out: dict) -> bool:
    """D4: assinatura órfã PAGA enquanto a registrada já está paga = cobrança em duplicidade comprovada.
    Cancela a órfã (com confirmação) e estorna TOTALMENTE cada cobrança paga dela, uma única vez cada.
    Sem prova (registrada não paga), flag desligado, boleto ou qualquer falha → False (revisão manual)."""
    from app.core.config import get_settings

    if not get_settings().ASAAS_AUTO_REFUND or not _registered_paid(db, sub):
        return False
    paid = [c for c in charges if c.get("status") == "approved"]
    if any(str(c.get("billing_type") or "").upper() == "BOLETO" for c in paid):
        return False
    if not cancel_confirmed(provider, psid):  # nada de estornar com a órfã ainda gerando cobranças
        return False
    _event(sub, "orphan_canceled", provider_subscription_id=psid, reason="paid_duplicate")
    done = {cid for e in sub.events or [] if e.get("kind") == "orphan_refunded" for cid in (e.get("charges") or [])}
    refunded, failed = [], []
    for c in paid:
        if c["id"] in done:
            continue
        try:
            provider.refund_payment(c["id"], f"Devolução automática CLIPIA: assinatura duplicada {psid}")
            refunded.append(c["id"])
        except Exception as e:  # noqa: BLE001
            failed.append(c["id"])
            log.error("Estorno da cobrança %s da assinatura órfã %s falhou: %s", c["id"], psid, payments.safe_error(e))
    if refunded:
        _event(sub, "orphan_refunded", provider_subscription_id=psid, charges=refunded)
    audit(db, actor_id=None, action="subscription.orphan_refunded", target_type="subscription", target_id=sub.id,
          data={"provider_subscription_id": psid, "refunded": refunded, "failed": failed,
                "amount": sum(float(c.get("transaction_amount") or 0) for c in paid if c["id"] in refunded)})
    out["orphans_refunded"] = out.get("orphans_refunded", 0) + len(refunded)
    if failed:
        _review_orphan(db, sub, psid, "refund_failed", out)
    return True


def _scan_orphans(db: Session, sub: Subscription, provider, out: dict) -> None:
    """Assinaturas ATIVAS no gateway com a referência deste registro que NÃO são a registrada.
    Cancela (com confirmação) só as criadas nas tentativas recentes e sem nenhum pagamento; o resto vai para revisão.
    A assinatura registrada nunca entra na varredura."""
    now, registered = utcnow(), sub.provider_subscription_id
    since = _orphan_since(sub.events, now)
    out["orphans_scanned"] = out.get("orphans_scanned", 0) + 1
    found = [x for x in provider.list_active_subscriptions_by_reference(str(sub.id)) if x["id"] != registered]
    for x in found:
        psid = x["id"]
        if any(e.get("kind") == "needs_review" and psid in (e.get("ids") or []) for e in sub.events or []):
            continue
        charges = provider.list_subscription_charges(psid)
        paid = any(c.get("status") in ("approved", "refunded", "refund_pending") for c in charges)
        recent = since is not None and x.get("date_created") and x["date_created"] >= since.isoformat()
        if paid and _refund_paid_orphan(db, sub, provider, psid, charges, out):
            continue
        if paid or not recent:
            _review_orphan(db, sub, psid, "paid" if paid else "outside_attempt_window", out)
            continue
        if sum(1 for e in sub.events or [] if e.get("kind") == "cancel_unconfirmed"
               and e.get("provider_subscription_id") == psid) >= ORPHAN_CANCEL_ATTEMPTS:
            _review_orphan(db, sub, psid, "cancel_unconfirmed", out)
            continue
        if cancel_confirmed(provider, psid):
            _event(sub, "orphan_canceled", provider_subscription_id=psid, reason="untracked")
            audit(db, actor_id=None, action="subscription.orphan_canceled", target_type="subscription", target_id=sub.id,
                  data={"provider_subscription_id": psid, "reason": "untracked", "registered": registered})
            out["orphans_canceled"] += 1
        else:
            _event(sub, "cancel_unconfirmed", provider_subscription_id=psid, reason="untracked")
            out["cancel_unconfirmed"] = out.get("cancel_unconfirmed", 0) + 1
    _event(sub, "orphans_checked", found=len(found))


def flag_suspected_orphan(db: Session, provider, provider_subscription_id: str) -> bool:
    """Webhook de cobrança de uma assinatura que o CLIPIA não conhece: se ela aponta para um registro local
    (externalReference) com outra assinatura registrada, marca para a varredura de órfãs. Nunca cancela aqui."""
    try:
        ref = provider.get_subscription(provider_subscription_id).get("external_reference")
        sid = uuid.UUID(str(ref))
    except (ProviderError, ProviderNotConfigured, TypeError, ValueError):
        return False
    sub = db.scalar(select(Subscription).where(Subscription.id == sid).with_for_update()
                    .execution_options(populate_existing=True))
    if not sub or sub.provider_subscription_id == provider_subscription_id:
        db.rollback()
        return False
    _event(sub, "orphan_suspected", provider_subscription_id=provider_subscription_id)
    db.commit()
    return True
