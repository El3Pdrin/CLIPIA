"""FASE 2: concorrência real no PostgreSQL (travas de linha, SKIP LOCKED e índice único parcial).
Roda somente com TEST_DATABASE_URL apontando para um PostgreSQL local; no SQLite (escritas serializadas) é ignorado."""
import os
import threading
import uuid

import pytest
from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.models import CreditTransaction, Payment, SubscriptionChange, User
from app.services import payments, subscriptions
from tests.conftest import make_user
from tests.test_asaas import API, CPF, TOKEN, _balance, _wh, asaas  # noqa: F401  (fixture)
from tests.test_asaas_idempotency_backoff import _active
from tests.test_asaas_recovery import _age

pytestmark = pytest.mark.skipif(not os.environ["DATABASE_URL"].startswith("postgresql"),
                                reason="concorrência real exige PostgreSQL (TEST_DATABASE_URL)")
N = 8


def _race(fn, n=N):
    """Executa fn(i) em n threads liberadas ao mesmo tempo; devolve resultados e exceções."""
    barrier, out = threading.Barrier(n), [None] * n

    def run(i):
        barrier.wait()
        try:
            out[i] = fn(i)
        except Exception as e:  # noqa: BLE001
            out[i] = e

    ts = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(120)
    return out


def _webhook(event, pid, event_id=None):
    with SessionLocal() as db:
        r = payments.handle_asaas_webhook(db, {"asaas-access-token": TOKEN},
                                          {"id": event_id or f"evt_{uuid.uuid4().hex}", "event": event, "payment": {"id": pid}})
        db.commit()
        return r


def _grants(user_id) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(CreditTransaction).where(
            CreditTransaction.user_id == user_id, CreditTransaction.type == "purchase")) or 0


def _checkout(client, h):
    r = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF},
                    headers={**h, "Idempotency-Key": uuid.uuid4().hex})
    assert r.status_code == 201, r.text
    with SessionLocal() as db:
        return db.get(Payment, uuid.UUID(r.json()["id"]))


def test_simultaneous_webhooks_credit_once(client, asaas):
    u, h = make_user(subscriber=True)
    p = _checkout(client, h)
    asaas.payments[p.provider_payment_id]["status"] = "RECEIVED"
    # mesmo evento reenviado em paralelo + eventos diferentes do mesmo pagamento
    res = _race(lambda i: _webhook("PAYMENT_RECEIVED" if i % 2 else "PAYMENT_CONFIRMED", p.provider_payment_id,
                                   event_id="evt_same" if i < 4 else None))
    assert not [r for r in res if isinstance(r, Exception) and "WebhookRetry" not in type(r).__name__], res
    assert _balance(client, h) == 100 and _grants(u.id) == 1


def test_reconcile_and_webhook_together_credit_once(client, asaas):
    u, h = make_user(subscriber=True)
    p = _checkout(client, h)
    asaas.payments[p.provider_payment_id]["status"] = "RECEIVED"
    _age(Payment, id=p.id)

    def go(i):
        if i % 2:
            return _webhook("PAYMENT_RECEIVED", p.provider_payment_id)
        with SessionLocal() as db:
            return payments.reconcile(db)

    _race(go)
    assert _balance(client, h) == 100 and _grants(u.id) == 1


def test_simultaneous_upgrades_create_a_single_charge(client, asaas):
    u, h = _active(client, asaas)

    def up(i):
        with SessionLocal() as db:
            user = db.get(User, u.id)
            ch, p = subscriptions.start_upgrade(db, user, "pro", "pix", idem_key=f"race-{i}")
            return str(p.id)

    res = _race(up)
    ok = {r for r in res if isinstance(r, str)}
    assert len(ok) == 1, res  # todas as respostas bem-sucedidas apontam para a MESMA cobrança
    assert len([c for c in asaas.calls if c[0] == "POST" and c[1] == "/payments"]) == 1
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(SubscriptionChange).where(
            SubscriptionChange.user_id == u.id, SubscriptionChange.status == "pending")) == 1


def test_simultaneous_subscribe_creates_a_single_subscription(client, asaas):
    u, h = make_user()

    def sub(i):
        with SessionLocal() as db:
            return str(subscriptions.start(db, db.get(User, u.id), "creator", "monthly", "pix", CPF, idem_key=f"s-{i}").id)

    res = _race(sub)
    assert len({r for r in res if isinstance(r, str)}) == 1, res
    assert len([c for c in asaas.calls if c[0] == "POST" and c[1] == "/subscriptions"]) == 1


def test_partial_unique_index_blocks_second_pending_upgrade_in_parallel(client, asaas):
    """Mesmo sem a trava da assinatura, o índice único parcial do banco barra o segundo upgrade pendente."""
    u, h = _active(client, asaas)
    with SessionLocal() as db:
        from app.models import Subscription

        sub = db.scalar(select(Subscription).where(Subscription.user_id == u.id))
        sid = sub.id

    def insert(i):
        with SessionLocal() as db:
            p = Payment(user_id=u.id, provider="asaas", method="upgrade", package_id="pro", credits=0, amount_cents=100,
                        status="pending", idempotency_key=f"idx-{i}", events=[], subscription_id=sid)
            db.add(p)
            db.flush()
            db.add(SubscriptionChange(subscription_id=sid, user_id=u.id, from_plan_id="creator", to_plan_id="pro",
                                      billing_cycle="monthly", from_amount_cents=2990, from_monthly_credits=120,
                                      to_amount_cents=5990, to_monthly_credits=300, amount_cents=100,
                                      period_end=sub.current_period_end, payment_id=p.id, status="pending", events=[]))
            db.commit()
            return "ok"

    res = _race(insert)
    assert res.count("ok") == 1 and all(type(r).__name__ == "IntegrityError" for r in res if r != "ok"), res
