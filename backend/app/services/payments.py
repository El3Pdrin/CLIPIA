"""Pagamentos: checkout idempotente, verificação do status SEMPRE no backend
(consulta ao provedor, nunca confiando no payload do webhook) e crédito único."""
import calendar
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, NotFound, ProviderError, ProviderNotConfigured, UserInputError
from app.models import BillingCustomer, CreditTransaction, Payment, Subscription, User, WebhookEvent, utcnow
from app.providers import registry
from app.services import credits, pricing
from app.services.audit import audit
from app.services.notifications import notify

log = logging.getLogger("payments")

STATUS_MAP = {
    "approved": "approved",
    "pending": "pending",
    "authorized": "pending",
    "in_process": "pending",
    "in_mediation": "pending",
    "rejected": "rejected",
    "cancelled": "rejected",
    "refunded": "refunded",
    "charged_back": "refunded",
}


def normalize_pending(raw_status) -> bool:
    from app.providers.asaas import normalize_status

    return normalize_status(raw_status) == "pending"


def is_test_mode(provider) -> bool:
    return bool(provider.is_mock or getattr(provider, "is_test", False))


def ensure_live(provider) -> None:
    """Em produção, provedor simulado ou ambiente de testes (Sandbox) nunca aceita compras: nada de créditos sem pagamento real."""
    if is_test_mode(provider) and get_settings().ENV == "production":
        raise ProviderNotConfigured("Pagamentos aguardando configuração do gateway")
    if not provider.configured():
        raise ProviderNotConfigured("Pagamentos aguardando configuração do gateway")


def valid_document(doc: str | None) -> str | None:
    """CPF (11) ou CNPJ (14) com dígitos verificadores válidos; retorna só os dígitos."""
    d = "".join(ch for ch in (doc or "") if ch.isdigit())
    if len(d) == 11 and len(set(d)) > 1:
        for n in (9, 10):
            s = sum(int(d[i]) * (n + 1 - i) for i in range(n))
            if (s * 10 % 11) % 10 != int(d[n]):
                return None
        return d
    if len(d) == 14 and len(set(d)) > 1:
        for n in (12, 13):
            w = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2][13 - n:]
            r = sum(int(d[i]) * w[i] for i in range(n)) % 11
            if (0 if r < 2 else 11 - r) != int(d[n]):
                return None
        return d
    return None


def ensure_customer(db: Session, user: User, provider, cpf_cnpj: str | None) -> str | None:
    """Cliente do usuário no gateway (uma vez). O CPF/CNPJ vai direto ao gateway e não é armazenado no CLIPIA."""
    if not getattr(provider, "needs_customer", False):
        return None
    row = db.scalar(select(BillingCustomer).where(BillingCustomer.user_id == user.id, BillingCustomer.provider == provider.name))
    if row:
        return row.provider_customer_id
    doc = valid_document(cpf_cnpj) if cpf_cnpj else None
    if cpf_cnpj and not doc:
        raise UserInputError("CPF ou CNPJ inválido")
    name = (user.profile.name if getattr(user, "profile", None) else None) or user.email.split("@")[0]
    try:
        cid = provider.find_or_create_customer(user_id=str(user.id), name=name, email=user.email, cpf_cnpj=doc)
    except ProviderError as e:
        if not doc and "CPF" in str(e):
            raise UserInputError("Informe seu CPF ou CNPJ para o primeiro pagamento", code="document_required") from None
        raise
    db.add(BillingCustomer(user_id=user.id, provider=provider.name, provider_customer_id=cid, document_last4=doc[-4:] if doc else None))
    db.flush()
    return cid


def billing_profile(db: Session, user: User) -> dict:
    provider = registry.get_payment()
    row = db.scalar(select(BillingCustomer).where(BillingCustomer.user_id == user.id, BillingCustomer.provider == provider.name))
    return {"provider": provider.name, "document_required": bool(getattr(provider, "needs_customer", False)) and not row,
            "document_last4": row.document_last4 if row else None, "methods": ["pix", "card", "boleto"] if provider.name == "asaas"
            else ["pix", "card"], "test_mode": is_test_mode(provider)}


def add_months(dt: datetime, months: int) -> datetime:
    dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt
    y, m = divmod(dt.month - 1 + months, 12)
    y, m = dt.year + y, m + 1
    return dt.replace(year=y, month=m, day=min(dt.day, calendar.monthrange(y, m)[1]))


def _event(p: Payment, kind: str, **data) -> None:
    p.events = [*(p.events or []), {"ts": utcnow().isoformat(), "kind": kind, **data}][-50:]


CALL_WINDOW = timedelta(seconds=120)


def provider_call_in_progress(events: list | None) -> bool:
    """Há uma criação no provedor iniciada há pouco e ainda sem resposta? (evita cobrança/assinatura em dobro)"""
    last = (events or [{}])[-1]
    return last.get("kind") == "creating" and datetime.fromisoformat(last["ts"]) > utcnow() - CALL_WINDOW


def create_checkout(db: Session, user: User, package_id: str, method: str, idem_key: str, cpf_cnpj: str | None = None) -> Payment:
    key = (idem_key or str(uuid.uuid4()))[:100]
    existing = db.scalar(select(Payment).where(Payment.user_id == user.id, Payment.idempotency_key == key).with_for_update())
    if existing:
        if provider_call_in_progress(existing.events):
            raise Conflict("Sua cobrança está sendo criada. Aguarde alguns segundos e tente novamente.")
        last = (existing.events or [{}])[-1].get("kind")
        if last not in ("creating", "create_failed"):
            return existing
        # a tentativa anterior não chegou a criar a cobrança: refaz no MESMO registro (mesma chave, mesmo valor)
    pkg = pricing.get_package(package_id)
    if pricing.value("ADDON_REQUIRES_SUBSCRIPTION"):
        sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
        if not sub or sub.status not in ("active", "past_due"):
            raise Conflict("Os pacotes de créditos adicionais são exclusivos para assinantes. Assine um plano para comprar.")
    provider = registry.get_payment()
    ensure_live(provider)
    if method == "boleto" and provider.name != "asaas":
        raise UserInputError("Boleto indisponível neste meio de pagamento")
    customer_id = ensure_customer(db, user, provider, cpf_cnpj)
    fields = dict(provider=provider.name, method=method, package_id=pkg["id"], credits=pkg["credits"],
                  amount_cents=pkg["price_cents"], status="pending", is_test=is_test_mode(provider))
    if existing:
        p = existing
        for k, v in fields.items():
            setattr(p, k, v)
    else:
        p = Payment(user_id=user.id, idempotency_key=key, events=[], **fields)
        db.add(p)
    _event(p, "creating", provider=provider.name)
    try:
        db.commit()  # registro local ANTES da cobrança no provedor: o webhook sempre encontra o pagamento (externalReference)
    except IntegrityError:
        db.rollback()
        return db.scalar(select(Payment).where(Payment.user_id == user.id, Payment.idempotency_key == key))
    extra = {"customer_id": customer_id, "method": method} if provider.needs_customer else {}
    try:
        data = provider.create_checkout(payment=p, package=pkg, payer_email=user.email, **extra)
    except Exception:
        db.rollback()
        # sem cobrança confirmada pelo provedor: fica recusado (um webhook posterior ainda pode aprová-lo)
        p.status = "rejected"
        _event(p, "create_failed", provider=provider.name)
        db.commit()
        raise
    p.provider_payment_id = data.get("provider_payment_id")
    p.provider_preference_id = data.get("preference_id")
    p.provider_status = data.get("provider_status")
    p.checkout_url = data.get("checkout_url")
    p.pix_qr_code = data.get("pix_qr_code")
    p.pix_qr_code_base64 = data.get("pix_qr_code_base64")
    p.bank_slip_url = data.get("bank_slip_url")
    _event(p, "created", provider=provider.name)
    db.commit()
    return p


def apply_provider_payment(db: Session, info: dict, source: str) -> Payment | None:
    """Aplica o status consultado no provedor. Idempotente e seguro contra webhooks duplicados."""
    ref = info.get("external_reference")
    try:
        pid = uuid.UUID(str(ref))
    except (TypeError, ValueError):
        return None
    p = db.scalar(select(Payment).where(Payment.id == pid).with_for_update())
    if not p:
        return None
    new = STATUS_MAP.get(str(info.get("status")), "pending")
    if p.provider_payment_id and info.get("id") and p.provider_payment_id != str(info["id"]) and p.method == "pix":
        _event(p, "id_mismatch", got=str(info["id"]))
        db.commit()
        return p
    p.provider_payment_id = p.provider_payment_id or str(info.get("id"))
    apply_status(db, p, new, info.get("transaction_amount"), info.get("status"), source)
    db.commit()
    return p


def apply_status(db: Session, p: Payment, new: str, amount, provider_status, source: str) -> str | None:
    """Transição de status de um pagamento (avulso ou cobrança de assinatura). Não faz commit.
    Retorna a transição efetivada ('approved' | 'rejected' | 'refunded') ou None."""
    p.provider_status = provider_status
    if new == "approved" and amount is not None and round(float(amount) * 100) != p.amount_cents:
        _event(p, "amount_mismatch", expected=p.amount_cents, got=amount, source=source)
        audit(db, actor_id=None, action="payment.amount_mismatch", target_type="payment", target_id=p.id,
              data={"expected_cents": p.amount_cents, "got": amount})
        return None
    _event(p, "status", status=provider_status, source=source)
    if p.method == "upgrade":
        from app.services import subscriptions

        return subscriptions.apply_upgrade_status(db, p, new)
    sub = p.method == "subscription"
    what = f"assinatura {p.package_id}" if sub else f"pacote {p.package_id}"
    if new == "approved" and p.status in ("pending", "rejected"):
        p.status, p.approved_at = "approved", utcnow()
        if sub:
            granted = grant_subscription_cycles(db, p)
            body = (f"{granted} créditos liberados agora; os demais são liberados mês a mês." if p.billing_cycle == "annual"
                    else f"{granted} créditos de assinatura somados ao seu saldo.")
        else:
            credits.add_credits(db, user_id=p.user_id, amount=p.credits, key=f"payment:{p.id}:credit", type_="purchase",
                                description=f"Créditos adicionais: {what} ({p.credits} créditos)"[:300], source="addon",
                                expires_at=credits.days_from_now(pricing.value("ADDON_CREDITS_VALID_DAYS")),
                                payment_id=p.id, is_test=p.is_test)
            body = f"{p.credits} créditos adicionais somados ao seu saldo."
        notify(db, p.user_id, "payment_approved", "Assinatura renovada" if sub else "Pagamento aprovado",
               body, "/app/creditos", dedupe_key=f"payment_approved:{p.id}")
        return "approved"
    if new == "rejected" and p.status == "pending":
        p.status = "rejected"
        notify(db, p.user_id, "payment_rejected", "Cobrança da assinatura recusada" if sub else "Pagamento recusado",
               "Pague a cobrança pendente ou atualize o meio de pagamento." if sub else "A cobrança venceu sem pagamento. Gere uma nova.",
               "/app/creditos", dedupe_key=f"payment_rejected:{p.id}")
        return "rejected"
    if new == "refunded" and p.status == "approved":
        p.status = "refunded"
        reverse_granted_credits(db, p)
        notify(db, p.user_id, "payment_refunded", "Pagamento estornado", "Os créditos correspondentes foram removidos.", "/app/creditos", dedupe_key=f"payment_refunded:{p.id}")
        return "refunded"
    return None


def reverse_granted_credits(db: Session, p: Payment) -> None:
    """Remove somente o que este pagamento de fato concedeu (plano anual/upgrade: ciclos já liberados)."""
    granted = int(db.scalar(select(func.coalesce(func.sum(CreditTransaction.amount), 0)).where(
        CreditTransaction.payment_id == p.id, CreditTransaction.amount > 0,
        CreditTransaction.type.in_(("purchase", "subscription")))) or 0)
    tx = credits.debit_credits(db, user_id=p.user_id, amount=granted, key=f"payment:{p.id}:chargeback", type_="chargeback",
                               description=f"Estorno do pagamento {p.id}", allow_partial=True, prefer_payment_id=p.id,
                               payment_id=p.id, is_test=p.is_test) if granted else None
    debited = -tx.amount if tx else 0
    if debited < granted:
        _event(p, "chargeback_shortfall", missing=granted - debited)
        audit(db, actor_id=None, action="payment.chargeback_shortfall", target_type="payment", target_id=p.id,
              data={"missing_credits": granted - debited})


def refresh_from_provider(db: Session, p: Payment, source: str = "poll") -> Payment:
    provider = registry.get_payment()
    # Pagamentos de outro gateway (ex.: histórico do Mercado Pago) são somente leitura.
    if p.status != "pending" or not p.provider_payment_id or p.provider != provider.name:
        return p
    if p.method == "subscription":
        from app.services import subscriptions

        return subscriptions.apply_charge(db, provider.get_subscription_charge(p.provider_payment_id), source) or p
    info = provider.get_payment(p.provider_payment_id)
    return apply_provider_payment(db, info, source) or p


# Webhook do Asaas: o que cada resultado significa e como o endpoint responde.
#   2xx (Asaas não reenvia; evento registrado em webhook_events para auditoria/reconciliação):
#     processed            status lido na API e aplicado (créditos só com pagamento confirmado na API)
#     duplicate            evento já tratado (mesmo id)
#     ignored              tipo de evento sem efeito no CLIPIA (registrado, nunca descartado em silêncio)
#     unknown_payment /    cobrança/assinatura existe no Asaas mas não pertence ao CLIPIA (log para análise)
#     unknown_subscription
#     not_found            o Asaas responde 404 e o CLIPIA não conhece o recurso: evento inválido, sem novas tentativas
#     needs_reconciliation recurso conhecido pelo CLIPIA continua 404 após várias entregas: para revisão manual
#   5xx (o Asaas reenvia):
#     retry                falha temporária (rede, 5xx/429 do Asaas) ou recurso conhecido ainda indisponível (404)
#   Erro interno inesperado → 500 (nada é gravado: transação desfeita) e o Asaas reenvia.
WEBHOOK_RETRY_LIMIT = 5  # entregas de um recurso conhecido que segue 404 antes de ir para reconciliação manual


class WebhookRetry(Exception):
    """Falha temporária: o endpoint responde 5xx para o Asaas reenviar o evento."""


def _known_resource(db: Session, kind: str, resource: str) -> bool:
    if kind == "payment":
        return bool(db.scalar(select(Payment.id).where(Payment.provider == "asaas", Payment.provider_payment_id == resource)))
    return bool(db.scalar(select(Subscription.id).where(Subscription.provider == "asaas",
                                                        Subscription.provider_subscription_id == resource)))


def _record_webhook(db: Session, row: WebhookEvent | None, **fields) -> None:
    if row is None:
        row = WebhookEvent(provider="asaas", **fields)
        try:
            with db.begin_nested():
                db.add(row)
        except IntegrityError:
            db.rollback()
            return
    else:
        for k, v in fields.items():
            setattr(row, k, v)
    db.commit()


def handle_asaas_webhook(db: Session, headers: dict, body: dict) -> str:
    """Webhook do Asaas: token próprio no header, dedupe pelo id do evento e status SEMPRE consultado na API.
    Levanta WebhookRetry em falha temporária (o endpoint responde 503)."""
    provider = registry.get_payment()
    if provider.name != "asaas" or not provider.verify_webhook(headers=headers, query={}):
        return "invalid_signature"
    event_id, event = str(body.get("id") or "")[:100], str(body.get("event") or "")[:64]
    if not event_id or not event:
        log.warning("Webhook Asaas sem id/evento: ignorado")
        return "ignored"
    row = db.scalar(select(WebhookEvent).where(WebhookEvent.provider == "asaas", WebhookEvent.event_id == event_id))
    attempts = 0
    if row is not None:
        if not row.result.startswith("retry:"):
            return "duplicate"
        attempts = int(row.result.split(":", 1)[1] or 0)  # entrega anterior falhou: processa de novo
    from app.services import subscriptions

    kind = "payment" if event.startswith("PAYMENT_") else "subscription" if event in (
        "SUBSCRIPTION_DELETED", "SUBSCRIPTION_INACTIVATED", "SUBSCRIPTION_UPDATED") else None
    resource = str((body.get(kind) or {}).get("id") or "")[:64] or None if kind else None
    result = "ignored"
    if kind and resource:
        try:
            if kind == "payment":
                info = provider.get_payment(resource)  # nunca confiar no payload
            else:
                info = provider.get_subscription(resource)
        except ProviderError as e:
            db.rollback()
            if getattr(e, "status_code", None) != 404:
                log.warning("Webhook Asaas %s: falha temporária ao consultar a API (%s)", event_id, e.message)
                raise WebhookRetry(e.message) from None
            if not _known_resource(db, kind, resource):
                log.warning("Webhook Asaas %s: %s %s inexistente no Asaas (evento inválido)", event_id, kind, resource)
                _record_webhook(db, row, event_id=event_id, event=event, resource_id=resource, result="not_found")
                return "not_found"
            attempts += 1
            if attempts >= WEBHOOK_RETRY_LIMIT:
                log.error("Webhook Asaas %s: %s %s conhecido segue 404 após %s entregas: reconciliar manualmente",
                          event_id, kind, resource, attempts)
                _record_webhook(db, row, event_id=event_id, event=event, resource_id=resource, result="needs_reconciliation")
                return "needs_reconciliation"
            _record_webhook(db, row, event_id=event_id, event=event, resource_id=resource, result=f"retry:{attempts}")
            raise WebhookRetry(f"{kind} ainda indisponível no Asaas") from None
        except ProviderNotConfigured as e:
            db.rollback()
            raise WebhookRetry(e.message) from None
        if kind == "payment":
            if info.get("subscription_id"):
                charge = {"id": info["id"], "subscription_id": info["subscription_id"], "status": info["status"],
                          "provider_status": info["provider_status"], "transaction_amount": info["transaction_amount"],
                          "due_date": info.get("due_date")}
                result = "processed" if subscriptions.apply_charge(db, charge, "webhook") else "unknown_subscription"
            else:
                result = "processed" if apply_provider_payment(db, info, "webhook") else "unknown_payment"
        else:
            sub = subscriptions.apply_provider_subscription(db, info, "webhook")
            result = "processed" if sub else "unknown_subscription"
        if result.startswith("unknown_"):
            log.warning("Webhook Asaas %s: %s %s não pertence ao CLIPIA (registrado para análise)", event_id, kind, resource)
    else:
        log.info("Webhook Asaas %s: evento %s sem efeito no CLIPIA (registrado)", event_id, event)
    try:
        with db.begin_nested():
            if row is None:
                db.add(WebhookEvent(provider="asaas", event_id=event_id, event=event, resource_id=resource, result=result))
            else:
                row.result, row.resource_id = result, resource
        db.commit()
    except IntegrityError:
        db.rollback()
        return "duplicate"
    return result


def sandbox_confirm(db: Session, user: User, payment_id) -> Payment:
    """Somente Asaas Sandbox: simula o pagamento no Asaas e lê o status de volta na API (sem atalhos locais)."""
    provider = registry.get_payment()
    p = db.get(Payment, payment_id)
    if not p or p.user_id != user.id or p.provider != "asaas" or not p.provider_payment_id:
        raise NotFound("Pagamento não encontrado")
    if not getattr(provider, "is_test", False) or get_settings().ENV == "production":
        raise NotFound("Indisponível")
    if p.status == "pending":
        provider.sandbox_confirm(p.provider_payment_id)
    return refresh_from_provider(db, p, "sandbox")


def handle_webhook(db: Session, headers: dict, query: dict, body: dict) -> str:
    provider = registry.get_payment()
    if not provider.verify_webhook(headers=headers, query=query):
        return "invalid_signature"
    topic = body.get("type") or query.get("type") or query.get("topic")
    data_id = (body.get("data") or {}).get("id") or query.get("data.id") or query.get("id")
    if not data_id:
        return "ignored"
    if topic in ("subscription_preapproval", "preapproval"):
        from app.services import subscriptions

        sub = subscriptions.apply_provider_subscription(db, provider.get_subscription(str(data_id)), "webhook")
        return "processed" if sub else "unknown_subscription"
    if topic in ("subscription_authorized_payment", "authorized_payment"):
        from app.services import subscriptions

        p = subscriptions.apply_charge(db, provider.get_subscription_charge(str(data_id)), "webhook")
        return "processed" if p else "unknown_subscription"
    if topic != "payment":
        return "ignored"
    info = provider.get_payment(str(data_id))  # nunca confiar no payload: consultar o provedor
    p = apply_provider_payment(db, info, "webhook")
    return "processed" if p else "unknown_payment"


def mock_approve(db: Session, user: User, payment_id) -> Payment:
    p = db.get(Payment, payment_id)
    if not p or p.user_id != user.id or p.provider != "mock":
        raise NotFound("Pagamento não encontrado")
    registry.get_payment().set_status(p.provider_payment_id, "approved")
    info = {"id": p.provider_payment_id, "status": "approved", "external_reference": str(p.id),
            "transaction_amount": p.amount_cents / 100}
    return apply_provider_payment(db, info, "mock") or p


def grant_subscription_cycles(db: Session, p: Payment) -> int:
    """Concede os créditos de assinatura de um pagamento aprovado, uma única vez por ciclo (cycle_key UNIQUE).
    Mensal: tudo na aprovação. Anual: 1/12 por mês a partir da aprovação. Retorna créditos concedidos agora."""
    if p.status != "approved" or not p.approved_at or not p.subscription_id:
        return 0
    annual = p.billing_cycle == "annual"
    per = p.credits // 12 if annual else p.credits
    if per <= 0:
        return 0
    now = utcnow()
    total = 0
    for k in range(12 if annual else 1):
        if annual and add_months(p.approved_at, k) > now:
            break
        key = f"payment:{p.id}:credit" if k == 0 else f"payment:{p.id}:cycle:{k}"
        if db.scalar(select(CreditTransaction.id).where(CreditTransaction.idempotency_key == key)):
            continue
        label = f"mês {k + 1} de 12" if annual else "mensal"
        credits.add_credits(db, user_id=p.user_id, amount=per, key=key, type_="subscription", source="subscription",
                            description=f"Assinatura {pricing.plan_name(p.package_id)} ({label}): {per} créditos",
                            subscription_id=p.subscription_id, cycle_key=f"subcycle:{p.id}:{k}", payment_id=p.id,
                            is_test=p.is_test)
        total += per
    return total
