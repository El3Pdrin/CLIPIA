"""P4: cobranças antigas, webhooks atrasados e eventos fora de ordem não alteram o estado atual da assinatura."""
import threading
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select, update

from app.core.db import SessionLocal
from app.models import CreditTransaction, Notification, Payment, Subscription
from app.services import maintenance, subscriptions
from app.services.payments import add_months
from tests.conftest import make_user
from tests.test_asaas import API, CPF, _balance, _wh, asaas  # noqa: F401  (fixture)

D1 = date.today() - timedelta(days=35)  # ciclo 1 (primeira cobrança)


def _m(d: date, n: int) -> date:
    return add_months(datetime.combine(d, time.min, tzinfo=UTC), n).date()


D0, D2, D3 = _m(D1, -1), _m(D1, 1), _m(D1, 2)


def _start(client, asaas, plan="creator"):
    u, h = make_user()
    client.post(f"{API}/subscriptions", json={"plan_id": plan, "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF},
                headers=h)
    sid = list(asaas.subs)[-1]
    first = next(k for k, v in asaas.payments.items() if v.get("subscription") == sid)
    asaas.payments[first]["dueDate"] = D1.isoformat()
    return u, h, sid, first


def _charge(asaas, sid, due: date, status="PENDING", value=None):
    pid = asaas.add_sub_payment(sid, value=value)
    asaas.payments[pid].update(dueDate=due.isoformat(), status=status)
    return pid


def _pay(client, asaas, pid, status="RECEIVED"):
    asaas.payments[pid]["status"] = status
    _wh(client, f"PAYMENT_{status}", pid)


def _sub(u):
    with SessionLocal() as db:
        return db.scalar(select(Subscription).where(Subscription.user_id == u.id))


def _end(u):
    e = _sub(u).current_period_end
    return (e.replace(tzinfo=UTC) if e.tzinfo is None else e).date()


def _notes(u, kind):
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == u.id,
                                                                               Notification.kind == kind))


def _grants(asaas_pid):
    with SessionLocal() as db:
        p = db.scalar(select(Payment).where(Payment.provider_payment_id == asaas_pid))
        return db.scalar(select(func.count()).select_from(CreditTransaction).where(
            CreditTransaction.payment_id == p.id, CreditTransaction.amount > 0))


def _active(client, asaas):
    """Assinatura ativa com o ciclo 1 pago."""
    u, h, sid, c1 = _start(client, asaas)
    _pay(client, asaas, c1)
    assert _sub(u).status == "active" and _balance(client, h) == 120 and _end(u) == D2
    return u, h, sid, c1


def test_old_payment_arriving_after_newer_confirmed_never_rewinds_cycle(client, asaas):
    u, h, sid, c1 = _start(client, asaas)
    c2 = _charge(asaas, sid, D2)
    _pay(client, asaas, c2)  # ciclo 2 confirmado primeiro
    assert _sub(u).status == "active" and _end(u) == D3 and _balance(client, h) == 120
    _pay(client, asaas, c1)  # pagamento do ciclo 1 chega atrasado
    _pay(client, asaas, c1)  # repetido
    s = _sub(u)
    assert s.status == "active" and _end(u) == D3 and s.plan_id == "creator" and _balance(client, h) == 240
    assert _grants(c1) == 1 and _grants(c2) == 1


def test_overdue_webhook_after_paid_renewal_keeps_subscription_active(client, asaas):
    u, h, sid, c1 = _active(client, asaas)
    c2 = _charge(asaas, sid, D2, status="CONFIRMED")
    _wh(client, "PAYMENT_CONFIRMED", c2)
    _wh(client, "PAYMENT_OVERDUE", c2)  # webhook de atraso entregue depois: o status é relido no Asaas (pago)
    old = _charge(asaas, sid, D0, status="OVERDUE")  # cobrança vencida de um ciclo já coberto, notificada tarde
    _wh(client, "PAYMENT_OVERDUE", old)
    _wh(client, "PAYMENT_OVERDUE", old)
    s = _sub(u)
    assert s.status == "active" and _end(u) == D3 and _balance(client, h) == 240
    assert _notes(u, "subscription_past_due") == 0 and _notes(u, "payment_rejected") == 0
    assert any(e["kind"] == "charge_ignored" and e["reason"] == "superseded" for e in s.events)


def test_two_cycles_processed_out_of_order_by_webhook_and_reconcile(client, asaas):
    # webhook: ciclo 2 pago chega antes do atraso do ciclo 1
    u, h, sid, c1 = _start(client, asaas)
    c2 = _charge(asaas, sid, D2, status="RECEIVED")
    _wh(client, "PAYMENT_RECEIVED", c2)
    asaas.payments[c1]["status"] = "OVERDUE"
    _wh(client, "PAYMENT_OVERDUE", c1)
    assert _sub(u).status == "active" and _end(u) == D3 and _balance(client, h) == 120
    assert _notes(u, "subscription_past_due") == 0
    # reconciliação: a API devolve as cobranças fora de ordem (mais nova primeiro); o resultado é o mesmo
    u2, h2, sid2, d1 = _start(client, asaas)
    asaas.payments[d1]["status"] = "OVERDUE"
    d2 = _charge(asaas, sid2, D2, status="RECEIVED")
    asaas.payments = {d2: asaas.payments.pop(d2), **asaas.payments}
    with SessionLocal() as db:  # assinatura já ativa por um ciclo antigo, aguardando a renovação
        db.execute(update(Subscription).where(Subscription.user_id == u2.id).values(status="active"))
        db.commit()
    maintenance.payments_reconcile_tick()
    maintenance.payments_reconcile_tick()
    s = _sub(u2)
    assert s.status == "active" and _end(u2) == D3 and _balance(client, h2) == 120 and _grants(d2) == 1
    assert _notes(u2, "subscription_past_due") == 0


def test_deleted_charge_late_webhook_is_not_delinquency_and_clears_past_due(client, asaas):
    u, h, sid, c1 = _active(client, asaas)
    c2 = _charge(asaas, sid, D2)
    asaas.payments[c2]["deleted"] = True  # excluída no Asaas antes de vencer
    _wh(client, "PAYMENT_DELETED", c2)
    s = _sub(u)
    assert s.status == "active" and _balance(client, h) == 120 and _notes(u, "payment_rejected") == 0
    # cobrança vencida (past_due) que depois é excluída: o atraso deixa de existir
    c3 = _charge(asaas, sid, D2, status="OVERDUE")
    _wh(client, "PAYMENT_OVERDUE", c3)
    assert _sub(u).status == "past_due" and _notes(u, "subscription_past_due") == 1
    asaas.payments[c3]["deleted"] = True
    _wh(client, "PAYMENT_DELETED", c3)
    _wh(client, "PAYMENT_DELETED", c3)
    s = _sub(u)
    assert s.status == "active" and _balance(client, h) == 120 and _end(u) == D2
    assert sum(e["kind"] == "past_due_cleared" for e in s.events) == 1


def test_payment_confirmed_after_past_due_reactivates_once(client, asaas):
    u, h, sid, c1 = _active(client, asaas)
    c2 = _charge(asaas, sid, D2, status="OVERDUE")
    _wh(client, "PAYMENT_OVERDUE", c2)  # inadimplência válida continua funcionando
    assert _sub(u).status == "past_due" and _notes(u, "subscription_past_due") == 1
    _pay(client, asaas, c2)
    _pay(client, asaas, c2, "CONFIRMED")
    _wh(client, "PAYMENT_OVERDUE", c2)  # atraso antigo reentregue: relido como pago
    assert _sub(u).status == "active" and _end(u) == D3 and _balance(client, h) == 240 and _grants(c2) == 1


def test_simultaneous_notifications_of_same_charge_grant_once(client, asaas):
    u, h, sid, c1 = _active(client, asaas)
    c2 = _charge(asaas, sid, D2, status="RECEIVED")
    info = {"id": c2, "subscription_id": sid, "status": "approved", "provider_status": "RECEIVED",
            "transaction_amount": asaas.payments[c2]["value"], "due_date": D2.isoformat(), "deleted": False}
    barrier, errors = threading.Barrier(2), []

    def run():
        try:
            with SessionLocal() as db:
                barrier.wait()
                subscriptions.apply_charge(db, info, "webhook")
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=run) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    assert _balance(client, h) == 240 and _grants(c2) == 1 and _end(u) == D3
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Payment).where(Payment.provider_payment_id == c2)) == 1


def test_renewal_by_webhook_reconcile_and_retries_grants_once(client, asaas):
    u, h, sid, c1 = _active(client, asaas)
    c2 = _charge(asaas, sid, D2, status="CONFIRMED")
    with SessionLocal() as db:
        db.execute(update(Subscription).where(Subscription.user_id == u.id).values(current_period_end=datetime.now(UTC)
                                                                                   + timedelta(days=1)))
        db.commit()
    maintenance.payments_reconcile_tick()
    _wh(client, "PAYMENT_CONFIRMED", c2)
    asaas.payments[c2]["status"] = "RECEIVED"
    _wh(client, "PAYMENT_RECEIVED", c2)
    maintenance.payments_reconcile_tick()
    assert _balance(client, h) == 240 and _grants(c2) == 1 and _grants(c1) == 1


def test_canceled_subscription_ignores_old_webhooks(client, asaas):
    u, h, sid, c1 = _active(client, asaas)
    c2 = _charge(asaas, sid, D2, status="OVERDUE")
    with SessionLocal() as db:
        db.execute(update(Subscription).where(Subscription.user_id == u.id).values(status="canceled"))
        db.commit()
    _wh(client, "PAYMENT_OVERDUE", c2)
    _wh(client, "PAYMENT_RECEIVED", c1)  # repetição antiga do ciclo já pago
    s = _sub(u)
    assert s.status == "canceled" and s.plan_id == "creator" and _end(u) == D2 and _balance(client, h) == 120
    assert _notes(u, "subscription_past_due") == 0 and _notes(u, "payment_rejected") == 0 and _grants(c1) == 1


def test_upgrade_then_webhook_of_previous_charge_keeps_new_plan(client, asaas):
    u, h, sid, c1 = _start(client, asaas)
    cur = date.today() - timedelta(days=5)  # ciclo atual em andamento (upgrade só dentro do período pago)
    asaas.payments[c1]["dueDate"] = cur.isoformat()
    _pay(client, asaas, c1)
    r = client.post(f"{API}/subscriptions/upgrade", json={"plan_id": "pro", "method": "pix"}, headers=h)
    assert r.status_code == 201
    upid = [k for k, v in asaas.payments.items() if not v.get("subscription")][-1]
    _pay(client, asaas, upid)
    s, bal = _sub(u), _balance(client, h)
    assert s.plan_id == "pro" and s.amount_cents == 5990
    _pay(client, asaas, c1)  # webhook atrasado da cobrança anterior ao upgrade
    old = _charge(asaas, sid, _m(cur, -1), status="OVERDUE", value=29.9)  # ciclo anterior vencido, notificado tarde
    _wh(client, "PAYMENT_OVERDUE", old)
    s = _sub(u)
    assert s.plan_id == "pro" and s.amount_cents == 5990 and s.status == "active" and _end(u) == _m(cur, 1)
    assert _balance(client, h) == bal and _grants(c1) == 1 and _notes(u, "subscription_past_due") == 0


# ---------- FASE 1A: M10 (downgrade agendado com cobrança vencida em aberto)

def _past_due_pro(client, asaas):
    u, h, sid, c1 = _start(client, asaas, plan="pro")
    _pay(client, asaas, c1)
    c2 = _charge(asaas, sid, D2, status="OVERDUE")
    _wh(client, "PAYMENT_OVERDUE", c2)
    assert _sub(u).status == "past_due" and _balance(client, h) == 300
    r = client.post(f"{API}/subscriptions/change-plan", json={"plan_id": "creator"}, headers=h)
    assert r.status_code == 200, r.text
    assert _sub(u).pending_plan_id == "creator"
    return u, h, sid, c2


def test_overdue_charge_paid_at_downgraded_price_applies_new_plan_once(client, asaas):
    u, h, sid, c2 = _past_due_pro(client, asaas)
    asaas.payments[c2]["value"] = 29.9  # o gateway atualizou a cobrança em aberto para o valor do novo plano
    _pay(client, asaas, c2)
    _pay(client, asaas, c2, "CONFIRMED")
    s = _sub(u)
    assert s.plan_id == "creator" and s.pending_plan_id is None and s.amount_cents == 2990 and s.status == "active"
    assert _balance(client, h) == 300 + 120 and _grants(c2) == 1 and _end(u) == D3
    with SessionLocal() as db:
        p = db.scalar(select(Payment).where(Payment.provider_payment_id == c2))
        assert p.status == "approved" and p.amount_cents == 2990 and p.credits == 120
        assert not any(e["kind"] == "amount_mismatch" for e in p.events)


def test_overdue_charge_paid_at_old_price_keeps_downgrade_for_next_cycle(client, asaas):
    u, h, sid, c2 = _past_due_pro(client, asaas)
    _pay(client, asaas, c2)  # o gateway manteve o valor antigo
    s = _sub(u)
    assert s.plan_id == "pro" and s.pending_plan_id == "creator" and _balance(client, h) == 600 and _grants(c2) == 1


def test_overdue_charge_paid_at_unexpected_price_goes_to_review(client, asaas):
    u, h, sid, c2 = _past_due_pro(client, asaas)
    asaas.payments[c2]["value"] = 40.0
    _pay(client, asaas, c2)
    s = _sub(u)
    assert s.plan_id == "pro" and s.pending_plan_id == "creator" and _balance(client, h) == 300
    with SessionLocal() as db:
        p = db.scalar(select(Payment).where(Payment.provider_payment_id == c2))
        assert p.status == "rejected" and any(e["kind"] == "amount_mismatch" for e in p.events)
