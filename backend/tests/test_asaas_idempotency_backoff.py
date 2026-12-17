"""FASE 1C: upgrade idempotente (P10), Idempotency-Key em assinar/trocar/upgrade (E12), backoff e fila manual (P6)."""
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from app.core.db import SessionLocal
from app.models import AdminAuditLog, Notification, Payment, Subscription, SubscriptionChange, utcnow
from app.services import payments
from tests.conftest import make_user
from tests.test_asaas import API, CPF, _balance, _wh, asaas  # noqa: F401  (fixture)
from tests.test_asaas_recovery import _age, _posts


def _active(client, asaas, plan="creator"):
    u, h = make_user()
    client.post(f"{API}/subscriptions", json={"plan_id": plan, "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF},
                headers=h)
    sid = [k for k in asaas.subs][-1]
    first = next(k for k, v in asaas.payments.items() if v.get("subscription") == sid)
    asaas.payments[first]["status"] = "RECEIVED"
    _wh(client, "PAYMENT_RECEIVED", first)
    return u, h


def _sub(u) -> Subscription:
    with SessionLocal() as db:
        return db.query(Subscription).filter_by(user_id=u.id).one()


def _upgrade(client, h, key=None, plan="pro"):
    return client.post(f"{API}/subscriptions/upgrade", json={"plan_id": plan, "method": "pix"},
                       headers={**h, **({"Idempotency-Key": key} if key else {})})


# ---------- P10: upgrade idempotente
def test_upgrade_retry_after_lost_response_reuses_the_same_charge(client, asaas):
    u, h = _active(client, asaas)
    asaas.lose.add("/payments")
    asaas.list_down = True  # nem a busca responde: a tentativa termina sem saber se a cobrança existe
    assert _upgrade(client, h, "k1").status_code >= 500
    asaas.list_down = False
    r = _upgrade(client, h, "k2")  # nova tentativa (outra chave): procura antes de criar
    assert r.status_code == 201, r.text
    up = r.json()["subscription"]["pending_upgrade"]
    assert up and up["pix_qr_code"]
    assert _posts(asaas, "/payments") == 1  # uma única cobrança pagável
    with SessionLocal() as db:
        assert db.query(SubscriptionChange).filter_by(subscription_id=_sub(u).id, status="pending").count() == 1
        assert db.get(Payment, uuid.UUID(up["payment_id"])).provider_payment_id in asaas.payments


def test_upgrade_retry_never_creates_while_lookup_is_down(client, asaas):
    u, h = _active(client, asaas)
    asaas.lose.add("/payments")
    asaas.list_down = True
    assert _upgrade(client, h, "k1").status_code >= 500
    assert _upgrade(client, h, "k2").status_code >= 500  # consulta ainda fora: não cria outra
    assert _posts(asaas, "/payments") == 1


def test_upgrade_retry_creates_new_charge_only_when_previous_does_not_exist(client, asaas):
    u, h = _active(client, asaas)
    asaas.down = True  # nada chega ao Asaas (HTTP 500: resultado incerto)
    assert _upgrade(client, h, "k1").status_code >= 500
    asaas.down = False
    r = _upgrade(client, h, "k2")  # a busca confirma que nada foi criado: só então cria a cobrança
    assert r.status_code == 201 and len([p for p in asaas.payments.values() if not p.get("subscription")]) == 1


def test_same_idempotency_key_returns_same_upgrade(client, asaas):
    u, h = _active(client, asaas)
    a = _upgrade(client, h, "same").json()["subscription"]["pending_upgrade"]
    b = _upgrade(client, h, "same").json()["subscription"]["pending_upgrade"]
    assert a["payment_id"] == b["payment_id"] and _posts(asaas, "/payments") == 1
    r = _upgrade(client, h, "same", plan="studio")
    assert r.status_code == 409 and r.json()["code"] == "idempotency_conflict"


def test_database_allows_a_single_pending_upgrade_per_subscription(client, asaas):
    u, h = _active(client, asaas)
    assert _upgrade(client, h, "k").status_code == 201
    with SessionLocal() as db:
        ch = db.query(SubscriptionChange).filter_by(subscription_id=_sub(u).id, status="pending").one()
        p = db.get(Payment, ch.payment_id)
        p2 = Payment(user_id=u.id, provider="asaas", method="upgrade", package_id="pro", credits=0, amount_cents=100,
                     status="pending", idempotency_key="dup", events=[], subscription_id=ch.subscription_id)
        db.add(p2)
        db.flush()
        db.add(SubscriptionChange(**{c: getattr(ch, c) for c in (
            "subscription_id", "user_id", "kind", "from_plan_id", "to_plan_id", "billing_cycle", "from_amount_cents",
            "from_monthly_credits", "to_amount_cents", "to_monthly_credits", "amount_cents", "credits_now",
            "monthly_credit_diff", "schedule", "period_end")}, payment_id=p2.id, status="pending", events=[]))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
        assert p.status == "pending"


# ---------- E12: Idempotency-Key em assinar e trocar plano
def test_subscribe_repeated_with_same_key_after_activation_returns_subscription(client, asaas):
    u, h = make_user()
    body = {"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF}
    assert client.post(f"{API}/subscriptions", json=body, headers={**h, "Idempotency-Key": "s1"}).status_code == 201
    sid = [k for k in asaas.subs][-1]
    first = next(k for k, v in asaas.payments.items() if v.get("subscription") == sid)
    asaas.payments[first]["status"] = "RECEIVED"
    _wh(client, "PAYMENT_RECEIVED", first)
    r = client.post(f"{API}/subscriptions", json=body, headers={**h, "Idempotency-Key": "s1"})  # reenvio do mesmo clique
    assert r.status_code == 201 and r.json()["subscription"]["status"] == "active"
    assert _posts(asaas, "/subscriptions") == 1
    assert client.post(f"{API}/subscriptions", json=body, headers={**h, "Idempotency-Key": "s2"}).status_code == 409


def test_change_plan_repeated_with_same_key_is_applied_once(client, asaas):
    u, h = _active(client, asaas, plan="pro")
    for _ in range(2):
        r = client.post(f"{API}/subscriptions/change-plan", json={"plan_id": "creator"}, headers={**h, "Idempotency-Key": "c1"})
        assert r.status_code == 200 and r.json()["subscription"]["pending_plan"]["id"] == "creator"
    assert len([c for c in asaas.calls if c[0] == "PUT"]) == 1
    with SessionLocal() as db:
        assert db.query(Notification).filter_by(user_id=u.id, kind="subscription_plan_change").count() == 1


# ---------- P6: backoff e fila manual
def _stuck(u, uncertain=True, **kw) -> uuid.UUID:
    with SessionLocal() as db:
        p = Payment(user_id=u.id, provider="asaas", method="pix", package_id="pequeno", credits=100, amount_cents=1990,
                    status="rejected", idempotency_key=f"stuck-{uuid.uuid4().hex}", is_test=True,
                    events=[{"ts": utcnow().isoformat(), "kind": "create_failed", "uncertain": uncertain}], **kw)
        db.add(p)
        db.commit()
        pid = p.id
    _age(Payment, id=pid)
    return pid


def _get(pid) -> Payment:
    with SessionLocal() as db:
        return db.get(Payment, pid)


def _round(limit=200):
    with SessionLocal() as db:
        return payments.reconcile(db, limit=limit)


def test_unresolved_payment_backs_off_and_goes_to_manual_queue(client, asaas):
    u, h = make_user()
    pid = _stuck(u)
    _round()
    p = _get(pid)
    assert p.reconcile_attempts == 1 and p.reconcile_state is None
    assert timedelta(minutes=29) < p.next_reconcile_at.replace(tzinfo=None) - utcnow().replace(tzinfo=None) <= timedelta(minutes=30)
    assert _round()["checked"] == 0  # dentro do intervalo: não consulta de novo
    for _ in range(payments.RECONCILE_MAX_ATTEMPTS - 1):
        _age(Payment, id=pid)
        _round()
    p = _get(pid)
    assert p.reconcile_state == "manual" and p.status == "rejected"  # nada é apagado nem alterado
    with SessionLocal() as db:
        assert db.query(AdminAuditLog).filter_by(action="payment.reconcile_manual", target_id=str(pid)).count() == 1
    _age(Payment, id=pid)
    assert _round()["checked"] == 0  # fila manual: fora da reconciliação automática


def test_backoff_grows_and_respects_cap():
    assert [payments.backoff_delay(n) for n in (1, 2, 3)] == [timedelta(minutes=30), timedelta(hours=1), timedelta(hours=2)]
    assert payments.backoff_delay(20) == payments.BACKOFF_CAP
    assert payments.backoff_delay(20, payments.PENDING_BACKOFF_CAP) == timedelta(hours=6)


def test_certain_refusal_never_enters_the_queue(client, asaas):
    u, h = make_user()
    pid = _stuck(u, uncertain=False)
    gets = len([c for c in asaas.calls if c[0] == "GET"])
    _round()
    assert _get(pid).reconcile_state == "done" and len([c for c in asaas.calls if c[0] == "GET"]) == gets


def test_many_unresolved_records_do_not_block_a_paid_payment(client, asaas):
    u, h = make_user(subscriber=True)
    stuck = [_stuck(u) for _ in range(5)]
    r = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF},
                    headers={**h, "Idempotency-Key": "paid"})
    paid = r.json()
    asaas.payments[_get(uuid.UUID(paid["id"])).provider_payment_id]["status"] = "RECEIVED"  # webhook perdido
    _age(Payment, id=uuid.UUID(paid["id"]))
    with SessionLocal() as db:  # os registros sem solução são os mais antigos: antes ocupavam o topo de toda rodada
        db.execute(update(Payment).where(Payment.id.in_(stuck)).values(updated_at=utcnow() - timedelta(hours=5)))
        db.commit()
    _round(limit=3)
    _round(limit=3)
    assert _get(uuid.UUID(paid["id"])).status == "approved" and _balance(client, h) == 100


def test_divergent_payment_goes_to_manual_queue(client, asaas):
    u, h = make_user()
    pid = _stuck(u)
    with SessionLocal() as db:
        p = db.get(Payment, pid)
        p.events = [*p.events, {"ts": utcnow().isoformat(), "kind": "amount_mismatch"}]
        db.commit()
    _age(Payment, id=pid)
    out = _round()
    assert _get(pid).reconcile_state == "manual" and out.get("manual") == 1


def test_admin_manual_queue_retry_and_resolve(client, asaas):
    u, h = make_user()
    _, ah = make_user(role="admin")
    pid = _stuck(u)
    with SessionLocal() as db:
        db.execute(update(Payment).where(Payment.id == pid).values(reconcile_state="manual", reconcile_attempts=8))
        db.commit()
    assert client.get(f"{API}/admin/reconciliation/manual", headers=h).status_code == 403
    items = client.get(f"{API}/admin/reconciliation/manual", headers=ah).json()["items"]
    assert [i["id"] for i in items] == [str(pid)] and items[0]["events"]
    assert client.post(f"{API}/admin/reconciliation/payment/{pid}/retry", headers=ah).status_code == 200
    p = _get(pid)
    assert p.reconcile_state is None and p.reconcile_attempts == 0 and p.next_reconcile_at is None
    assert client.post(f"{API}/admin/reconciliation/payment/{pid}/resolve", json={"reason": "x"}, headers=ah).status_code == 422
    r = client.post(f"{API}/admin/reconciliation/payment/{pid}/resolve", json={"reason": "Conferido no Asaas"}, headers=ah)
    assert r.status_code == 200
    p = _get(pid)
    assert p.reconcile_state == "done" and p.status == "rejected"  # status e créditos intactos
    with SessionLocal() as db:
        assert db.query(AdminAuditLog).filter_by(action="payment.reconcile_resolved", target_id=str(pid)).one().reason \
            == "Conferido no Asaas"
