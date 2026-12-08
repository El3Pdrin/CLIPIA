from datetime import UTC, datetime, timedelta

from app.core.db import SessionLocal
from app.models import Subscription
from app.providers import registry
from app.providers.payment import compute_mp_signature
from tests.conftest import make_user

API = "/api/v1"
SECRET = "test-webhook-secret"


def _webhook(client, topic: str, data_id: str, request_id="req-s"):
    ts = "1704908010"
    sig = compute_mp_signature(SECRET, data_id, request_id, ts)
    return client.post(f"{API}/payments/webhook/mercadopago", params={"data.id": data_id, "type": topic},
                       json={"type": topic, "data": {"id": data_id}},
                       headers={"x-signature": f"ts={ts},v1={sig}", "x-request-id": request_id})


def _balance(client, h):
    return client.get(f"{API}/credits/wallet", headers=h).json()["balance"]


def _provider_id(sub_id: str) -> str:
    s = SessionLocal()
    try:
        return s.get(Subscription, __import__("uuid").UUID(sub_id)).provider_subscription_id
    finally:
        s.close()


def test_plans_public_and_single_subscription(client):
    plans = client.get(f"{API}/subscriptions/plans").json()
    assert plans and all(p["monthly_credits"] > 0 and p["price_label"].startswith("R$") for p in plans)
    _, h = make_user()
    assert client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"] is None
    assert client.post(f"{API}/subscriptions", json={"plan_id": "nao-existe"}, headers=h).status_code == 400
    s1 = client.post(f"{API}/subscriptions", json={"plan_id": plans[0]["id"]}, headers=h).json()["subscription"]
    assert s1["status"] == "pending" and s1["is_test"]
    again = client.post(f"{API}/subscriptions", json={"plan_id": plans[0]["id"]}, headers=h).json()["subscription"]
    assert again["id"] == s1["id"]  # idempotente
    assert _balance(client, h) == 0  # nenhum crédito antes da cobrança confirmada
    active = client.post(f"{API}/subscriptions/mock-charge", headers=h).json()["subscription"]
    assert active["status"] == "active" and active["current_period_end"]
    assert _balance(client, h) == plans[0]["monthly_credits"]
    r = client.post(f"{API}/subscriptions", json={"plan_id": plans[1]["id"]}, headers=h)
    assert r.status_code == 409  # uma única assinatura
    kinds = {n["kind"] for n in client.get(f"{API}/notifications", headers=h).json()["items"]}
    assert {"subscription_activated", "payment_approved"} <= kinds


def test_webhooks_activate_charge_once_and_renew(client):
    _, h = make_user()
    plan = client.get(f"{API}/subscriptions/plans").json()[0]
    sub = client.post(f"{API}/subscriptions", json={"plan_id": plan["id"]}, headers=h).json()["subscription"]
    psid = _provider_id(sub["id"])
    prov = registry.get_payment()
    prov.set_subscription_status(psid, "authorized")
    assert _webhook(client, "subscription_preapproval", psid).json()["status"] == "processed"
    assert client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]["status"] == "active"
    c1 = prov.add_charge(psid, plan["price_cents"])
    for _ in range(3):  # webhook duplicado credita uma única vez
        assert _webhook(client, "subscription_authorized_payment", c1).json()["status"] == "processed"
    assert _balance(client, h) == plan["monthly_credits"]
    end1 = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]["current_period_end"]
    c2 = prov.add_charge(psid, plan["price_cents"])
    _webhook(client, "subscription_authorized_payment", c2)
    me = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]
    assert _balance(client, h) == 2 * plan["monthly_credits"] and me["current_period_end"] > end1
    pays = [p for p in client.get(f"{API}/payments", headers=h).json() if p["method"] == "subscription"]
    assert len(pays) == 2 and all(p["status"] == "approved" for p in pays)
    # valor divergente: não credita
    c3 = prov.add_charge(psid, plan["price_cents"] - 100)
    _webhook(client, "subscription_authorized_payment", c3)
    assert _balance(client, h) == 2 * plan["monthly_credits"]
    # cobrança recusada → pendente de pagamento
    c4 = prov.add_charge(psid, plan["price_cents"], status="rejected")
    _webhook(client, "subscription_authorized_payment", c4)
    assert client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]["status"] == "past_due"
    # estorno remove os créditos daquela cobrança
    prov._charges[c2]["status"] = "refunded"
    _webhook(client, "subscription_authorized_payment", c2)
    assert _balance(client, h) == plan["monthly_credits"]
    # assinatura de terceiros/desconhecida
    assert _webhook(client, "subscription_authorized_payment", prov.add_charge("mock-sub-x", 100)).json()["status"] == "unknown_subscription"


def test_cancel_keeps_access_until_period_end_and_credits(client):
    _, h = make_user()
    plan = client.get(f"{API}/subscriptions/plans").json()[0]
    client.post(f"{API}/subscriptions", json={"plan_id": plan["id"]}, headers=h)
    client.post(f"{API}/subscriptions/mock-charge", headers=h)
    c = client.post(f"{API}/subscriptions/cancel", headers=h).json()["subscription"]
    assert c["status"] == "active" and c["cancel_at_period_end"] and c["canceled_at"]
    assert client.post(f"{API}/subscriptions/cancel", headers=h).status_code == 404
    assert client.post(f"{API}/subscriptions", json={"plan_id": plan["id"]}, headers=h).status_code == 409
    assert client.post(f"{API}/subscriptions/mock-charge", headers=h).status_code == 404  # sem novas cobranças
    s = SessionLocal()
    sub = s.get(Subscription, __import__("uuid").UUID(c["id"]))
    sub.current_period_end = datetime.now(UTC) - timedelta(minutes=1)
    s.commit()
    s.close()
    assert client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]["status"] == "canceled"
    assert _balance(client, h) == plan["monthly_credits"]  # créditos não expiram
    again = client.post(f"{API}/subscriptions", json={"plan_id": plan["id"]}, headers=h).json()["subscription"]
    assert again["id"] == c["id"] and again["status"] == "pending"  # reassinatura reaproveita a assinatura única


def test_pending_cancel_and_isolation(client):
    _, h = make_user()
    _, h2 = make_user()
    plan = client.get(f"{API}/subscriptions/plans").json()[0]
    client.post(f"{API}/subscriptions", json={"plan_id": plan["id"]}, headers=h)
    assert client.get(f"{API}/subscriptions/me", headers=h2).json()["subscription"] is None
    assert client.post(f"{API}/subscriptions/cancel", headers=h2).status_code == 404
    assert client.post(f"{API}/subscriptions/cancel", headers=h).json()["subscription"]["status"] == "canceled"


def test_transactions_filters_and_tool(client):
    _, h = make_user(balance=100)
    client.post(f"{API}/subscriptions", json={"plan_id": client.get(f"{API}/subscriptions/plans").json()[0]["id"]}, headers=h)
    client.post(f"{API}/subscriptions/mock-charge", headers=h)
    entradas = client.get(f"{API}/credits/transactions", params={"kind": "entradas"}, headers=h).json()
    assert entradas["total"] >= 1 and all(t["amount"] > 0 for t in entradas["items"])
    assert client.get(f"{API}/credits/transactions", params={"tool": "clipes"}, headers=h).json()["total"] == 0
    assert client.get(f"{API}/credits/transactions", params={"tool": "x"}, headers=h).status_code == 422
