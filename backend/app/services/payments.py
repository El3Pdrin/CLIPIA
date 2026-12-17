"""Pagamentos: checkout idempotente, verificação do status SEMPRE no backend
(consulta ao provedor, nunca confiando no payload do webhook) e crédito único."""
import calendar
import logging
import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select, update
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


def outcome_unknown(exc: Exception) -> bool:
    """Falha sem resposta conclusiva do provedor (timeout, conexão, HTTP 5xx): a cobrança PODE ter sido criada.
    HTTP 4xx = o provedor recusou o pedido (nada foi criado)."""
    if isinstance(exc, ProviderNotConfigured):
        return False
    code = getattr(exc, "status_code", None)
    return not (isinstance(code, int) and 400 <= code < 500)


BILLING = {"pix": "PIX", "card": "CREDIT_CARD", "boleto": "BOLETO"}


def store_checkout(p: Payment, data: dict, provider_name: str, kind: str = "created", billing: str | None = None) -> None:
    p.provider_payment_id = data.get("provider_payment_id")
    p.provider_preference_id = data.get("preference_id")
    for k in ("provider_status", "checkout_url", "pix_qr_code", "pix_qr_code_base64", "bank_slip_url"):
        setattr(p, k, data.get(k))
    billing = billing or data.get("billing_type")
    _event(p, kind, provider=provider_name, **({"billing": billing} if billing else {}))


def billing_of(p: Payment) -> str | None:
    """Forma de pagamento no gateway (o upgrade guarda a forma escolhida nos eventos)."""
    if p.method in BILLING:
        return BILLING[p.method]
    return next((e["billing"] for e in reversed(p.events or []) if e.get("billing")), None)


def fill_extras(db: Session, p: Payment, provider) -> bool:
    """Complementos consultados DEPOIS de gravar o id externo (QR Code do Pix). Não faz commit.
    Falha não desfaz a cobrança: fica pendente e a próxima consulta do pagamento tenta de novo."""
    billing = billing_of(p)
    if p.pix_qr_code or not p.provider_payment_id or billing != "PIX":
        return True
    try:
        extra = provider.checkout_extras(p.provider_payment_id, billing)
    except Exception as exc:  # cobrança existe: nunca tratar como "não criada"
        if (p.events or [{}])[-1].get("kind") != "extras_failed":
            _event(p, "extras_failed", error=type(exc).__name__)
        log.warning("Pagamento %s: QR Code do Pix ainda indisponível (%s)", p.id, type(exc).__name__)
        return False
    p.pix_qr_code, p.pix_qr_code_base64 = extra.get("pix_qr_code") or p.pix_qr_code, \
        extra.get("pix_qr_code_base64") or p.pix_qr_code_base64
    return True


def find_lost_charge(db: Session, p: Payment, provider) -> dict | None:
    """Cobrança criada no provedor para este registro cuja resposta se perdeu (busca pela externalReference).
    Nunca cria cobrança. Valor diferente do registro: auditado e tratado como conflito (revisão manual)."""
    found = provider.find_payment_by_reference(str(p.id))
    if not found:
        return None
    if found.get("duplicates"):
        audit(db, actor_id=None, action="payment.duplicate_charges", target_type="payment", target_id=p.id,
              data={"kept": found.get("provider_payment_id"), "others": found["duplicates"]})
    amount = found.get("amount")
    if amount is not None and round(float(amount) * 100) != p.amount_cents:
        _event(p, "recover_mismatch", got=amount, provider_payment_id=found.get("provider_payment_id"))
        audit(db, actor_id=None, action="payment.recover_mismatch", target_type="payment", target_id=p.id,
              data={"expected_cents": p.amount_cents, "got": amount, "provider_payment_id": found.get("provider_payment_id")})
        return {"mismatch": True}
    return found


def _recover_after_failure(db: Session, p: Payment, provider, exc: Exception) -> bool:
    """Após falha na criação: se o resultado é incerto, procura a cobrança no provedor e a adota (sem criar outra)."""
    if not outcome_unknown(exc):
        return False
    try:
        found = find_lost_charge(db, p, provider)
    except Exception:  # consulta também falhou: fica para a próxima tentativa/reconciliação (que consulta antes de criar)
        log.warning("Pagamento %s: resultado da criação incerto e consulta indisponível", p.id)
        return False
    if not found or found.get("mismatch"):
        return False
    store_checkout(p, found, provider.name, "recovered")
    return True


def create_checkout(db: Session, user: User, package_id: str, method: str, idem_key: str, cpf_cnpj: str | None = None) -> Payment:
    key = (idem_key or str(uuid.uuid4()))[:100]
    existing = db.scalar(select(Payment).where(Payment.user_id == user.id, Payment.idempotency_key == key).with_for_update())
    if existing:
        if provider_call_in_progress(existing.events):
            raise Conflict("Sua cobrança está sendo criada. Aguarde alguns segundos e tente novamente.")
        last = (existing.events or [{}])[-1].get("kind")
        if last not in ("creating", "create_failed"):
            return existing
        # tentativa anterior sem resposta conclusiva: antes de criar, procura a cobrança no provedor (resposta perdida)
        prev = registry.get_payment()
        if existing.provider == prev.name:
            found = find_lost_charge(db, existing, prev)  # falha na consulta propaga: nunca cria sem conferir
            if found and found.get("mismatch"):
                db.commit()
                raise Conflict("Encontramos uma cobrança anterior diferente desta compra e ela será revisada. "
                               "Inicie uma nova compra.", code="payment_review")
            if found:
                existing.status = "pending"
                store_checkout(existing, found, prev.name, "recovered")
                db.commit()
                return refresh_from_provider(db, existing, "recovery")  # também busca o QR Code que faltar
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
    except Exception as exc:
        db.rollback()
        if _recover_after_failure(db, p, provider, exc):
            db.commit()  # id externo gravado antes de qualquer consulta complementar
            fill_extras(db, p, provider)
            db.commit()
            return p
        # sem cobrança confirmada pelo provedor: fica recusado (um webhook posterior ainda pode aprová-lo)
        p.status = "rejected"
        _event(p, "create_failed", provider=provider.name, uncertain=outcome_unknown(exc))
        db.commit()
        raise
    store_checkout(p, data, provider.name, billing=BILLING.get(method))
    db.commit()  # id externo gravado ANTES das consultas complementares (QR Code): falha nelas não perde a cobrança
    fill_extras(db, p, provider)
    db.commit()
    return p


def apply_provider_payment(db: Session, info: dict, source: str) -> Payment | None:
    """Aplica o status consultado no provedor. Idempotente e seguro contra webhooks duplicados."""
    ref = info.get("external_reference")
    try:
        pid = uuid.UUID(str(ref))
    except (TypeError, ValueError):
        return None
    db.flush()  # a leitura abaixo recarrega do banco: alterações pendentes da sessão são gravadas antes
    p = db.scalar(select(Payment).where(Payment.id == pid).with_for_update().execution_options(populate_existing=True))
    if not p:
        return None
    new = STATUS_MAP.get(str(info.get("status")), "pending")
    if p.provider_payment_id and info.get("id") and p.provider_payment_id != str(info["id"]) and p.method == "pix":
        if not any(e.get("kind") == "id_mismatch" and e.get("got") == str(info["id"]) for e in p.events or []):
            _event(p, "id_mismatch", got=str(info["id"]))  # registrado uma vez (sem ruído a cada consulta)
        db.commit()
        return p
    p.provider_payment_id = p.provider_payment_id or str(info.get("id"))
    apply_status(db, p, new, info.get("transaction_amount"), info.get("status"), source)
    db.commit()
    return p


def apply_status(db: Session, p: Payment, new: str, amount, provider_status, source: str,
                 notify_rejected: bool = True) -> str | None:
    """Transição de status de um pagamento (avulso ou cobrança de assinatura). Não faz commit.
    Retorna a transição efetivada ('approved' | 'rejected' | 'refunded') ou None.
    notify_rejected=False: cobrança excluída/superada (não é inadimplência) — registra sem avisar o usuário."""
    changed = p.provider_status != provider_status
    p.provider_status = provider_status
    if new == "approved" and amount is not None and round(float(amount) * 100) != p.amount_cents:
        if not any(e.get("kind") == "amount_mismatch" and e.get("got") == amount for e in p.events or []):
            _event(p, "amount_mismatch", expected=p.amount_cents, got=amount, source=source)  # uma vez por valor
            audit(db, actor_id=None, action="payment.amount_mismatch", target_type="payment", target_id=p.id,
                  data={"expected_cents": p.amount_cents, "got": amount})
        return None
    if changed:  # consultas repetidas sem mudança não apagam o histórico (limite de 50 eventos)
        _event(p, "status", status=provider_status, source=source)
    if new == "refund_pending":
        # E6: estorno pedido/em processamento ou disputa de chargeback vencida: nada muda até o desfecho
        if changed:
            _event(p, "refund_pending", status=provider_status, source=source)
        return None
    if p.method == "upgrade":
        from app.services import subscriptions

        return subscriptions.apply_upgrade_status(db, p, new)
    sub = p.method == "subscription"
    what = f"assinatura {p.package_id}" if sub else f"pacote {p.package_id}"
    if new == "approved" and p.status == "refunded":
        # E6: estorno negado/cancelado ou chargeback revertido (disputa vencida): o pagamento volta a valer e os
        # créditos retirados no estorno são devolvidos uma única vez
        p.status = "approved"
        back = regrant_reversed_credits(db, p)
        notify(db, p.user_id, "payment_approved", "Pagamento confirmado novamente",
               f"{back} créditos devolvidos ao seu saldo." if back else "O pagamento voltou a ser confirmado.",
               "/app/creditos", dedupe_key=f"payment_reapproved:{p.id}:{_rounds(p)}")
        return "approved"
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
        if not notify_rejected:
            return "rejected"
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


def _rounds(p: Payment) -> int:
    """Quantas vezes o pagamento voltou a valer depois de um estorno (cada rodada tem chaves próprias)."""
    return sum(1 for e in p.events or [] if e.get("kind") == "regranted")


def _credit_sum(db: Session, p: Payment, *conds) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(CreditTransaction.amount), 0)).where(
        CreditTransaction.payment_id == p.id, *conds)) or 0)


def reverse_granted_credits(db: Session, p: Payment) -> None:
    """Remove somente o que este pagamento de fato concedeu e ainda não foi retirado (plano anual/upgrade: ciclos
    já liberados; estorno repetido depois de uma devolução: só o que foi devolvido)."""
    net = _credit_sum(db, p, CreditTransaction.type.in_(("purchase", "subscription", "chargeback")))
    n = _rounds(p)
    key = f"payment:{p.id}:chargeback" + (f":{n}" if n else "")
    tx = credits.debit_credits(db, user_id=p.user_id, amount=net, key=key, type_="chargeback",
                               description=f"Estorno do pagamento {p.id}", allow_partial=True, prefer_payment_id=p.id,
                               payment_id=p.id, is_test=p.is_test) if net > 0 else None
    debited = -tx.amount if tx else 0
    if debited < max(net, 0):
        _event(p, "chargeback_shortfall", missing=net - debited)
        audit(db, actor_id=None, action="payment.chargeback_shortfall", target_type="payment", target_id=p.id,
              data={"missing_credits": net - debited})


def regrant_reversed_credits(db: Session, p: Payment) -> int:
    """E6: devolve exatamente o que os estornos deste pagamento retiraram (nunca mais do que foi concedido)."""
    removed = -_credit_sum(db, p, CreditTransaction.type == "chargeback")
    back = _credit_sum(db, p, CreditTransaction.idempotency_key.like(f"payment:{p.id}:regrant:%"))
    amount = removed - back
    n = _rounds(p)
    _event(p, "regranted", credits=max(amount, 0))
    audit(db, actor_id=None, action="payment.reapproved", target_type="payment", target_id=p.id,
          data={"credits_returned": max(amount, 0)})
    if amount <= 0:
        return 0
    sub = p.method == "subscription"
    days = pricing.value("ADDON_CREDITS_VALID_DAYS")
    expires = (p.approved_at or utcnow()) + timedelta(days=days) if not sub and days else None
    credits.add_credits(db, user_id=p.user_id, amount=amount, key=f"payment:{p.id}:regrant:{n}",
                        type_="subscription" if sub else "purchase", source="subscription" if sub else "addon",
                        description=f"Pagamento {p.id} confirmado novamente: créditos devolvidos"[:300],
                        expires_at=expires, subscription_id=p.subscription_id if sub else None,
                        payment_id=p.id, is_test=p.is_test)
    return amount


# ---------- D4: devolução automática de valor pago em duplicidade comprovada
def _refund_manual(db: Session, p: Payment, reason: str) -> str:
    _event(p, "refund_manual", reason=reason[:200])
    to_manual(db, Payment, p, f"devolução manual: {reason}")
    return "manual"


def refund_duplicate(db: Session, p: Payment, reason: str) -> str:
    """Estorna TOTALMENTE uma cobrança paga em duplicidade comprovada (chamador garante a prova). Não faz commit.
    Idempotente (uma única solicitação por pagamento), auditado, nunca mais que o valor pago (estorno total, sem valor).
    Boleto, flag desligado, gateway sem suporte ou falha → fila manual. Créditos só mudam com o webhook REFUNDED.
    Retorna 'requested' | 'manual' | 'skipped'."""
    if any(e.get("kind") in ("refund_requested", "refund_manual") for e in p.events or []):
        return "skipped"
    if p.status != "approved" or not p.provider_payment_id:
        return "skipped"
    provider = registry.get_payment()
    if not get_settings().ASAAS_AUTO_REFUND:
        return _refund_manual(db, p, f"{reason}; estorno automático desligado")
    if p.provider != provider.name:
        return _refund_manual(db, p, f"{reason}; pagamento de outro gateway")
    if billing_of(p) == "BOLETO":
        return _refund_manual(db, p, f"{reason}; boleto exige dados bancários do pagador")
    try:
        r = provider.refund_payment(p.provider_payment_id, f"Devolução automática CLIPIA: {reason}")
    except NotImplementedError:
        return _refund_manual(db, p, f"{reason}; gateway sem estorno automático")
    except Exception as e:  # noqa: BLE001 - nada estornado com certeza: revisão humana (nunca tenta de novo sozinho)
        log.error("Estorno automático do pagamento %s falhou: %s", p.id, safe_error(e))
        audit(db, actor_id=None, action="payment.refund_failed", target_type="payment", target_id=p.id,
              data={"reason": reason[:200], "error": safe_error(e)[:300]})
        return _refund_manual(db, p, f"{reason}; falha no estorno ({type(e).__name__})")
    _event(p, "refund_requested", reason=reason[:200], provider_status=r.get("provider_status"))
    audit(db, actor_id=None, action="payment.refund_requested", target_type="payment", target_id=p.id,
          data={"reason": reason[:200], "amount_cents": p.amount_cents, "provider_payment_id": p.provider_payment_id,
                "provider_status": r.get("provider_status")})
    log.warning("Pagamento %s: estorno automático solicitado (%s)", p.id, reason)
    return "requested"


def refresh_from_provider(db: Session, p: Payment, source: str = "poll") -> Payment:
    provider = registry.get_payment()
    # Pagamentos de outro gateway (ex.: histórico do Mercado Pago) são somente leitura.
    if p.status != "pending" or not p.provider_payment_id or p.provider != provider.name:
        return p
    if p.method == "subscription":
        from app.services import subscriptions

        return subscriptions.apply_charge(db, provider.get_subscription_charge(p.provider_payment_id), source) or p
    if not p.pix_qr_code and billing_of(p) == "PIX" and fill_extras(db, p, provider):
        db.commit()
    info = provider.get_payment(p.provider_payment_id)
    return apply_provider_payment(db, info, source) or p


RECONCILE_MIN_AGE = timedelta(minutes=10)  # não disputa com uma criação/webhook em andamento
RECONCILE_MAX_AGE = timedelta(days=35)
REVIEW_KINDS = frozenset({"amount_mismatch", "id_mismatch", "recover_mismatch"})  # divergência: só revisão manual


def needs_review(p: Payment) -> bool:
    return any(e.get("kind") in REVIEW_KINDS for e in p.events or [])


# ---------- P6: backoff e fila manual da reconciliação (pagamentos e assinaturas)
# O webhook segue imediato; o backoff só espaça as consultas da reconciliação a registros que não se resolvem, para que
# eles não ocupem a rodada inteira. Fila manual = intervenção humana (painel admin); nada é apagado.
RECONCILE_MAX_ATTEMPTS = 8                 # ~2,5 dias de tentativas sem solução → fila manual
BACKOFF_BASE = timedelta(minutes=30)
BACKOFF_CAP = timedelta(hours=24)
PENDING_BACKOFF_CAP = timedelta(hours=6)  # cobrança existente aguardando pagamento: webhook perdido detectado em até 6 h


def backoff_delay(attempts: int, cap: timedelta = BACKOFF_CAP) -> timedelta:
    return min(BACKOFF_BASE * (2 ** max(0, attempts - 1)), cap)


def reconcile_due(model, now: datetime):
    """Registro na fila normal da reconciliação e com a próxima consulta vencida."""
    return and_(model.reconcile_state.is_(None), or_(model.next_reconcile_at.is_(None), model.next_reconcile_at <= now))


def _set_reconcile(db: Session, model, rid, **values) -> None:
    # updated_at mantido: o controle da reconciliação não conta como alteração do registro (janelas de idade intactas)
    db.execute(update(model).where(model.id == rid).values(updated_at=model.updated_at, **values)
               .execution_options(synchronize_session=False))


def to_manual(db: Session, model, obj, reason: str, attempts: int | None = None) -> None:
    kind = model.__tablename__[:-1]
    _set_reconcile(db, model, obj.id, reconcile_state="manual",
                   **({"reconcile_attempts": attempts} if attempts is not None else {}))
    audit(db, actor_id=None, action=f"{kind}.reconcile_manual", target_type=kind, target_id=obj.id,
          data={"reason": reason[:300], "attempts": attempts if attempts is not None else obj.reconcile_attempts})
    log.error("Reconciliação: %s %s enviado para a fila manual (%s)", kind, obj.id, reason[:300])


def schedule_retry(db: Session, model, obj, *, reason: str = "sem solução", manual_after: int | None = RECONCILE_MAX_ATTEMPTS,
                   cap: timedelta = BACKOFF_CAP) -> str:
    """Mais uma rodada sem solução: espaça a próxima consulta; após o máximo de tentativas vai para a fila manual."""
    n = (obj.reconcile_attempts or 0) + 1
    if manual_after and n >= manual_after:
        to_manual(db, model, obj, f"{reason} após {n} tentativas", attempts=n)
        return "manual"
    _set_reconcile(db, model, obj.id, reconcile_attempts=n, next_reconcile_at=utcnow() + backoff_delay(n, cap))
    return "backoff"


def reset_reconcile(db: Session, model, obj) -> None:
    if obj.reconcile_attempts or obj.next_reconcile_at:
        _set_reconcile(db, model, obj.id, reconcile_attempts=0, next_reconcile_at=None)


def retry_after_error(db: Session, model, rid, e: BaseException) -> None:
    """Erro inesperado num registro: ele também entra no backoff (nunca trava a fila voltando ao topo a cada rodada)."""
    try:
        obj = db.get(model, rid, populate_existing=True)
        if obj is not None:
            schedule_retry(db, model, obj, reason=f"erro {type(e).__name__}")
        db.commit()
    except Exception:  # noqa: BLE001 - a próxima rodada tenta de novo
        db.rollback()


def _reconcilable(provider_name: str, now: datetime):
    return and_(Payment.provider == provider_name, Payment.updated_at < now - RECONCILE_MIN_AGE,
                Payment.updated_at > now - RECONCILE_MAX_AGE, reconcile_due(Payment, now),
                or_(Payment.status == "pending",
                    and_(Payment.status == "rejected", Payment.provider_payment_id.is_(None), Payment.method != "subscription")))


def reconcile_fatal(e: BaseException) -> bool:
    """Erros que encerram a rodada em vez de seguir registro a registro: tempo-limite da task e banco indisponível."""
    from celery.exceptions import SoftTimeLimitExceeded
    from sqlalchemy.exc import InterfaceError, OperationalError

    return isinstance(e, (SoftTimeLimitExceeded, OperationalError, InterfaceError))


def safe_error(e: BaseException) -> str:
    """Descrição do erro para log, sem segredos (chaves, tokens, senhas em URLs)."""
    from app.services.billing_monitor import redact

    return redact(f"{type(e).__name__}: {e}")


def reconcile(db: Session, limit: int = 200, deadline: float | None = None) -> dict:
    """Reconciliação periódica (webhook ou resposta de criação perdidos): SÓ consulta o provedor, nunca cria cobrança.
    Cada pagamento é processado com trava de linha e dados recarregados do banco (registros ocupados são pulados), e as
    condições são conferidas de novo sob a trava. Créditos só por apply_status com pagamento confirmado. Idempotente."""
    provider = registry.get_payment()
    out = {"checked": 0, "recovered": 0, "updated": 0, "errors": 0}
    if provider.is_mock or not provider.configured():
        return out
    ids = list(db.scalars(select(Payment.id).where(_reconcilable(provider.name, utcnow()))
                          .order_by(Payment.next_reconcile_at.is_not(None), Payment.next_reconcile_at, Payment.updated_at)
                          .limit(limit)))
    db.rollback()
    for pid in ids:
        if deadline is not None and time.monotonic() > deadline:
            out["stopped"] = True
            break
        try:
            p = db.scalar(select(Payment).where(Payment.id == pid, _reconcilable(provider.name, utcnow()))
                          .with_for_update(skip_locked=True).execution_options(populate_existing=True))
            if p is None:
                db.rollback()
                continue
            if needs_review(p):  # divergência: só intervenção humana (sai da fila em vez de ocupar a rodada)
                to_manual(db, Payment, p, "divergência em revisão")
                db.commit()
                out["manual"] = out.get("manual", 0) + 1
                continue
            last = (p.events or [{}])[-1]
            if p.provider_payment_id is None and p.status == "rejected" and last.get("kind") == "create_failed" \
                    and last.get("uncertain") is False:
                _set_reconcile(db, Payment, p.id, reconcile_state="done")  # recusa certa (4xx): nada foi criado no provedor
                db.commit()
                continue
            out["checked"] += 1
            before = p.status
            if p.provider_payment_id is None:
                if last.get("kind") not in ("creating", "create_failed"):
                    schedule_retry(db, Payment, p, manual_after=None)
                    db.commit()
                    continue
                found = find_lost_charge(db, p, provider)
                if not found or found.get("mismatch"):
                    db.commit()
                    if found and found.get("mismatch"):
                        to_manual(db, Payment, p, "cobrança recuperada com valor divergente")
                        out["manual"] = out.get("manual", 0) + 1
                    elif schedule_retry(db, Payment, p, reason="cobrança não encontrada") == "manual":
                        out["manual"] = out.get("manual", 0) + 1
                    db.commit()
                    continue
                store_checkout(p, found, provider.name, "recovered")
                if p.status == "rejected":
                    # P16: a cobrança existe e pode ser paga; volta a pending para seguir na reconciliação
                    # (rejected com id do gateway sai da fila e um pagamento posterior com webhook perdido nunca creditaria)
                    p.status = "pending"
                    _event(p, "reopened", source="reconcile")
                db.flush()  # apply_provider_payment recarrega a linha do banco: grava antes o que foi recuperado
                out["recovered"] += 1
                from app.services import subscriptions

                if subscriptions.discard_duplicate_upgrade_charge(db, p, provider):
                    out["duplicates_deleted"] = out.get("duplicates_deleted", 0) + 1
                else:
                    apply_provider_payment(db, provider.get_payment(p.provider_payment_id), "reconcile")
            else:
                refresh_from_provider(db, p, "reconcile")
            db.commit()
            if p.status in ("approved", "refunded") or (p.status == "rejected" and p.provider_payment_id):
                reset_reconcile(db, Payment, p)  # resolvido: sai da fila pelas regras normais
            elif needs_review(p):
                to_manual(db, Payment, p, "divergência em revisão")
                out["manual"] = out.get("manual", 0) + 1
            elif p.status == "pending" and p.provider_payment_id:
                schedule_retry(db, Payment, p, manual_after=None, cap=PENDING_BACKOFF_CAP)  # aguardando o pagamento
            elif schedule_retry(db, Payment, p) == "manual":
                out["manual"] = out.get("manual", 0) + 1
            db.commit()
        except (ProviderError, ProviderNotConfigured) as e:  # falha do provedor (geral): sem backoff, a próxima rodada tenta
            db.rollback()
            out["errors"] += 1
            log.warning("Reconciliação do pagamento %s adiada: %s", pid, e.message)
            continue
        except Exception as e:  # noqa: BLE001 — P12: um registro com erro inesperado não derruba a rodada
            db.rollback()
            if reconcile_fatal(e):
                raise
            out["errors"] += 1
            log.error("Reconciliação do pagamento %s falhou: %s", pid, safe_error(e))
            retry_after_error(db, Payment, pid, e)
            continue
        out["updated"] += p.status != before
    stuck = db.scalar(select(func.count()).select_from(WebhookEvent).where(
        WebhookEvent.provider == provider.name, WebhookEvent.result == "needs_reconciliation")) or 0
    db.rollback()
    if stuck:
        log.error("Há %s webhook(s) do %s aguardando reconciliação manual", stuck, provider.name)
    out["needs_manual"] = stuck
    return out


# Webhook do Asaas: o que cada resultado significa e como o endpoint responde.
#   2xx (Asaas não reenvia; evento registrado em webhook_events para auditoria/reconciliação):
#     processed            status lido na API e aplicado (créditos só com pagamento confirmado na API)
#     duplicate            evento já tratado (mesmo id)
#     ignored              tipo de evento sem efeito no CLIPIA (registrado, nunca descartado em silêncio)
#     unknown_payment /    cobrança/assinatura existe no Asaas mas não pertence ao CLIPIA (log para análise)
#     unknown_subscription
#     not_found            o Asaas responde 404 e o CLIPIA não conhece o recurso: evento inválido, sem novas tentativas
#     needs_reconciliation recurso conhecido pelo CLIPIA continua 404 após várias entregas: para revisão manual
#     orphan_suspected     cobrança de assinatura não registrada cuja externalReference é de um cliente CLIPIA:
#                          marcada para a varredura de órfãs da reconciliação (nunca cancela no webhook)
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
                          "due_date": info.get("due_date"), "deleted": info.get("deleted", False)}
                result = "processed" if subscriptions.apply_charge(db, charge, "webhook") else "unknown_subscription"
                if result == "unknown_subscription" and subscriptions.flag_suspected_orphan(db, provider, info["subscription_id"]):
                    result = "orphan_suspected"  # cobrança de assinatura não registrada de um cliente CLIPIA: varredura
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
