"""FASE 1D: estornos e chargebacks (E6), ciclo desfeito (E7), devolução automática de duplicidade (D4) e remoção da
cobrança de upgrade duplicada (P10). Somente a API simulada do Asaas."""
import uuid
from datetime import date, timedelta

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import AdminAuditLog, Payment, Subscription, SubscriptionChange, utcnow
from app.services import credits
from tests.conftest import make_user
from tests.test_asaas import API, CPF, _balance, _wh, asaas  # noqa: F401  (fixture)
from tests.test_asaas_idempotency_backoff import _active, _upgrade
from tests.test_asaas_out_of_order import _pay
from tests.test_asaas_recovery import _age, _age_sub_events, _reconcile, _sub_of


def _buy(client, asaas, h, method="pix"):
    r = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": method, "cpf_cnpj": CPF},
                    headers={**h, "Idempotency-Key": uuid.uuid4().hex})
    pid = uuid.UUID(r.json()["id"])
    with SessionLocal() as db:
        ext = db.get(Payment, pid).provider_payment_id
    _pay(client, asaas, ext)
    return pid, ext


def _p(pid) -> Payment:
    with SessionLocal() as db:
        return db.get(Payment, pid)


def _calls(asaas, method, suffix=""):
    return [c for c in asaas.calls if c[0] == method and c[1].endswith(suffix)]


def _audits(action):
    with SessionLocal() as db:
        return db.query(AdminAuditLog).filter_by(action=action).count()


# ---------- E6: pedido de estorno não é estorno; créditos voltam se o pagamento voltar a valer
def test_refund_request_keeps_credits_until_refunded(client, asaas):
    u, h = make_user(subscriber=True)
    pid, ext = _buy(client, asaas, h)
    assert _balance(client, h) == 100
    for st, ev in (("REFUND_REQUESTED", "PAYMENT_REFUND_IN_PROGRESS"), ("REFUND_IN_PROGRESS", "PAYMENT_REFUND_IN_PROGRESS")):
        asaas.payments[ext]["status"] = st
        _wh(client, ev, ext)
        assert _balance(client, h) == 100 and _p(pid).status == "approved"
    asaas.payments[ext]["status"] = "RECEIVED"  # estorno negado/cancelado
    _wh(client, "PAYMENT_REFUND_DENIED", ext)
    assert _balance(client, h) == 100 and _p(pid).status == "approved"
    asaas.payments[ext]["status"] = "REFUNDED"
    _wh(client, "PAYMENT_REFUNDED", ext)
    assert _balance(client, h) == 0 and _p(pid).status == "refunded"


def test_chargeback_won_returns_credits_once_and_can_repeat(client, asaas):
    u, h = make_user(subscriber=True)
    pid, ext = _buy(client, asaas, h)
    _pay(client, asaas, ext, "CHARGEBACK_REQUESTED")
    assert _balance(client, h) == 0 and _p(pid).status == "refunded"
    _pay(client, asaas, ext, "AWAITING_CHARGEBACK_REVERSAL")  # disputa vencida, aguardando repasse: nada muda
    assert _balance(client, h) == 0
    _pay(client, asaas, ext, "RECEIVED")
    _pay(client, asaas, ext, "RECEIVED")  # webhook repetido
    assert _balance(client, h) == 100 and _p(pid).status == "approved"
    _pay(client, asaas, ext, "CHARGEBACK_REQUESTED")  # novo chargeback: retira de novo (chaves por rodada)
    assert _balance(client, h) == 0
    _pay(client, asaas, ext, "RECEIVED")
    assert _balance(client, h) == 100


def test_regrant_returns_only_what_the_chargeback_removed(client, asaas):
    u, h = make_user(subscriber=True)
    pid, ext = _buy(client, asaas, h)
    with SessionLocal() as db:  # o cliente já gastou 60 créditos
        credits.debit_credits(db, user_id=u.id, amount=60, key=f"spend-{pid}", type_="admin_adjust", description="uso")
        db.commit()
    _pay(client, asaas, ext, "CHARGEBACK_REQUESTED")
    assert _balance(client, h) == 0 and _audits("payment.chargeback_shortfall") == 1
    _pay(client, asaas, ext, "RECEIVED")
    assert _balance(client, h) == 40  # devolve os 40 retirados, nunca os 100


# ---------- E7: estorno de cobrança da assinatura desfaz o ciclo
def _paid_sub(client, asaas, due: date):
    u, h = make_user()
    client.post(f"{API}/subscriptions", json={"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF},
                headers=h)
    sid = list(asaas.subs)[-1]
    c1 = next(k for k, v in asaas.payments.items() if v.get("subscription") == sid)
    asaas.payments[c1]["dueDate"] = due.isoformat()
    _pay(client, asaas, c1)
    return u, h, c1


def _sub(u) -> Subscription:
    with SessionLocal() as db:
        return db.scalar(select(Subscription).where(Subscription.user_id == u.id))


def test_chargeback_of_current_cycle_reverts_period_and_dispute_won_restores_it(client, asaas):
    due = date.today() - timedelta(days=10)
    u, h, c1 = _paid_sub(client, asaas, due)
    end = _sub(u).current_period_end
    assert _sub(u).status == "active" and _balance(client, h) == 120
    _pay(client, asaas, c1, "CHARGEBACK_REQUESTED")
    s = _sub(u)
    assert s.status == "past_due" and s.current_period_end.date() == due and _balance(client, h) == 0
    assert _audits("subscription.cycle_reverted") == 1
    _pay(client, asaas, c1, "RECEIVED")  # disputa vencida: o ciclo volta a estar pago
    s = _sub(u)
    assert s.status == "active" and s.current_period_end == end and _balance(client, h) == 120


def test_refund_request_of_subscription_charge_changes_nothing(client, asaas):
    u, h, c1 = _paid_sub(client, asaas, date.today() - timedelta(days=10))
    end = _sub(u).current_period_end
    _pay(client, asaas, c1, "REFUND_REQUESTED")
    s = _sub(u)
    assert s.status == "active" and s.current_period_end == end and _balance(client, h) == 120


# ---------- D4: devolução automática do upgrade que não pôde ser aplicado
def _stale_upgrade(client, asaas, method="pix"):
    u, h = _active(client, asaas)
    r = client.post(f"{API}/subscriptions/upgrade", json={"plan_id": "pro", "method": method}, headers=h)
    assert r.status_code == 201, r.text
    upid = [k for k, v in asaas.payments.items() if not v.get("subscription")][-1]
    assert client.post(f"{API}/subscriptions/cancel", headers=h).status_code == 200  # assinatura mudou antes do pagamento
    _pay(client, asaas, upid)
    with SessionLocal() as db:
        p = db.scalar(select(Payment).where(Payment.provider_payment_id == upid))
    return u, h, upid, p.id


def test_paid_stale_upgrade_is_refunded_once_automatically(client, asaas):
    u, h, upid, pid = _stale_upgrade(client, asaas)
    assert len(_calls(asaas, "POST", f"/payments/{upid}/refund")) == 1
    assert _audits("payment.refund_requested") == 1 and _sub(u).plan_id == "creator" and _balance(client, h) == 120
    _wh(client, "PAYMENT_RECEIVED", upid)  # reentrega do webhook: nenhuma nova solicitação
    asaas.payments[upid]["status"] = "RECEIVED"
    _wh(client, "PAYMENT_CONFIRMED", upid)
    assert len(_calls(asaas, "POST", "/refund")) == 1
    _pay(client, asaas, upid, "REFUNDED")
    assert _p(pid).status == "refunded" and _balance(client, h) == 120


def test_auto_refund_disabled_goes_to_manual_queue(client, asaas, monkeypatch):
    monkeypatch.setattr(get_settings(), "ASAAS_AUTO_REFUND", False)
    u, h, upid, pid = _stale_upgrade(client, asaas)
    assert not _calls(asaas, "POST", "/refund") and _p(pid).reconcile_state == "manual"


def test_boleto_and_refund_failure_go_to_manual_queue(client, asaas):
    u, h, upid, pid = _stale_upgrade(client, asaas, method="boleto")
    assert not _calls(asaas, "POST", "/refund") and _p(pid).reconcile_state == "manual"
    asaas.refund_fail = True
    u2, h2, upid2, pid2 = _stale_upgrade(client, asaas)
    assert _p(pid2).reconcile_state == "manual" and _audits("payment.refund_failed") == 1
    assert _p(pid2).status == "approved"  # nada estornado: créditos e status intactos


# ---------- D4: assinatura órfã paga com a registrada já paga
def _orphan_paid(client, asaas, pay_registered: bool):
    u, h = make_user()
    asaas.list_down = True
    asaas.lose.add("/subscriptions")
    body = {"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF}
    client.post(f"{API}/subscriptions", json=body, headers=h)
    s1 = next(iter(asaas.subs))
    asaas.list_down = False
    asaas.unlisted.add(s1)
    client.post(f"{API}/subscriptions", json=body, headers=h)
    asaas.unlisted.discard(s1)
    s2 = _sub_of(u.id).provider_subscription_id
    if pay_registered:
        _pay(client, asaas, next(k for k, v in asaas.payments.items() if v.get("subscription") == s2))
    orphan_charge = next(k for k, v in asaas.payments.items() if v.get("subscription") == s1)
    asaas.payments[orphan_charge]["status"] = "RECEIVED"
    _wh(client, "PAYMENT_RECEIVED", orphan_charge)
    _age_sub_events(u.id)
    return u, s1, orphan_charge


def test_paid_orphan_with_registered_paid_is_canceled_and_refunded(client, asaas):
    u, s1, charge = _orphan_paid(client, asaas, pay_registered=True)
    out = _reconcile()["subscriptions"]
    assert out.get("orphans_refunded") == 1 and asaas.subs[s1].get("deleted")
    assert len(_calls(asaas, "POST", f"/payments/{charge}/refund")) == 1
    assert _audits("subscription.orphan_refunded") == 1
    for _ in range(2):
        _age_sub_events(u.id)
        _reconcile()
    assert len(_calls(asaas, "POST", "/refund")) == 1  # nunca duas vezes


def test_paid_orphan_without_registered_payment_goes_to_review(client, asaas):
    u, s1, charge = _orphan_paid(client, asaas, pay_registered=False)
    out = _reconcile()["subscriptions"]
    assert out.get("orphans_review") == 1 and not _calls(asaas, "POST", "/refund")


# ---------- P10: cobrança de upgrade recuperada de uma operação já substituída
def test_recovered_upgrade_charge_of_replaced_operation_is_deleted(client, asaas):
    u, h = _active(client, asaas)
    asaas.lose.add("/payments")
    asaas.list_down = True
    assert _upgrade(client, h, "k1").status_code >= 500
    old = [k for k, v in asaas.payments.items() if not v.get("subscription")][-1]
    asaas.unlisted.add(old)  # a busca ainda não enxerga a cobrança da tentativa incerta
    asaas.list_down = False
    assert _upgrade(client, h, "k2").status_code == 201  # nova operação (a anterior não foi encontrada)
    asaas.unlisted.discard(old)
    with SessionLocal() as db:
        first = db.scalar(select(SubscriptionChange).where(SubscriptionChange.status == "canceled",
                                                           SubscriptionChange.user_id == u.id))
        pid = first.payment_id
    _age(Payment, id=pid)
    out = _reconcile()["payments"]
    assert out.get("duplicates_deleted") == 1 and asaas.payments[old].get("deleted")
    assert _p(pid).status == "rejected" and _audits("payment.duplicate_deleted") == 1
    assert len([k for k, v in asaas.payments.items() if not v.get("subscription") and not v.get("deleted")]) == 1
