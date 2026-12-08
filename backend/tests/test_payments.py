from app.providers import registry
from app.providers.payment import compute_mp_signature, verify_mp_signature
from tests.conftest import make_user

API = "/api/v1"
SECRET = "test-webhook-secret"


def _webhook(client, provider_payment_id: str, request_id="req-1", secret=SECRET):
    ts = "1704908010"
    sig = compute_mp_signature(secret, provider_payment_id, request_id, ts)
    return client.post(
        f"{API}/payments/webhook/mercadopago",
        params={"data.id": provider_payment_id, "type": "payment"},
        json={"type": "payment", "action": "payment.updated", "data": {"id": provider_payment_id}},
        headers={"x-signature": f"ts={ts},v1={sig}", "x-request-id": request_id},
    )


def _balance(client, h):
    return client.get(f"{API}/credits/wallet", headers=h).json()["balance"]


def test_packages_and_pricing(client):
    pk = client.get(f"{API}/credits/packages").json()
    assert [(p["id"], p["credits"], p["price_cents"]) for p in pk] == [
        ("pequeno", 100, 2490), ("medio", 250, 5490), ("grande", 600, 11990), ("premium", 1500, 24990)]
    assert pk[0]["price_label"] == "R$ 24,90"
    pr = client.get(f"{API}/credits/pricing").json()
    assert pr["story"] == {"30": 18, "60": 30, "120": 55, "300": 125}
    assert pr["edits"]["scene_image"] == 5 and pr["edits"]["caption"] == 0


def test_checkout_idempotent_and_mock_approve(client):
    _, h = make_user(subscriber=True)
    hh = {**h, "Idempotency-Key": "buy-1"}
    a = client.post(f"{API}/payments/checkout", json={"package_id": "medio", "method": "pix"}, headers=hh).json()
    b = client.post(f"{API}/payments/checkout", json={"package_id": "medio", "method": "pix"}, headers=hh).json()
    assert a["id"] == b["id"] and a["status"] == "pending" and a["is_test"] and a["pix_qr_code"].startswith("MOCK")
    assert client.post(f"{API}/payments/checkout", json={"package_id": "xxx", "method": "pix"}, headers=h).status_code == 400
    r = client.post(f"{API}/payments/{a['id']}/mock-approve", headers=h)
    assert r.json()["status"] == "approved"
    client.post(f"{API}/payments/{a['id']}/mock-approve", headers=h)
    assert _balance(client, h) == 250


def test_duplicate_webhook_credits_once(client):
    _, h = make_user(subscriber=True)
    p = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "card"}, headers=h).json()
    pay = client.get(f"{API}/payments", headers=h).json()[0]
    from app.core.db import SessionLocal
    from app.models import Payment

    s = SessionLocal()
    ppid = s.get(Payment, __import__("uuid").UUID(p["id"])).provider_payment_id
    s.close()
    registry.get_payment().set_status(ppid, "approved")
    for i in range(3):
        r = _webhook(client, ppid, request_id=f"req-{i}")
        assert r.status_code == 200 and r.json()["status"] == "processed"
    assert _balance(client, h) == 100
    assert client.get(f"{API}/payments/{pay['id']}", headers=h).json()["status"] == "approved"
    txs = [t for t in client.get(f"{API}/credits/transactions", headers=h).json()["items"] if t["type"] == "purchase"]
    assert len(txs) == 1


def test_webhook_invalid_signature_rejected(client):
    _, h = make_user(subscriber=True)
    client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix"}, headers=h)
    r = _webhook(client, "mock-abc", secret="wrong")
    assert r.status_code == 401
    r = client.post(f"{API}/payments/webhook/mercadopago", json={"type": "payment", "data": {"id": "1"}})
    assert r.status_code == 401
    assert _balance(client, h) == 0


def test_rejected_and_refunded_payment(client):
    _, h = make_user(subscriber=True)
    from app.core.db import SessionLocal
    from app.models import Payment

    def ppid(pid):
        s = SessionLocal()
        v = s.get(Payment, __import__("uuid").UUID(pid)).provider_payment_id
        s.close()
        return v

    p1 = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix"}, headers=h).json()
    registry.get_payment().set_status(ppid(p1["id"]), "rejected")
    _webhook(client, ppid(p1["id"]))
    assert client.get(f"{API}/payments/{p1['id']}", headers=h).json()["status"] == "rejected"
    assert _balance(client, h) == 0

    p2 = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix"}, headers=h).json()
    registry.get_payment().set_status(ppid(p2["id"]), "approved")
    _webhook(client, ppid(p2["id"]))
    assert _balance(client, h) == 100
    registry.get_payment().set_status(ppid(p2["id"]), "refunded")
    _webhook(client, ppid(p2["id"]), request_id="r2")
    _webhook(client, ppid(p2["id"]), request_id="r3")
    assert client.get(f"{API}/payments/{p2['id']}", headers=h).json()["status"] == "refunded"
    assert _balance(client, h) == 0


def test_signature_manifest_format():
    from app.providers.payment import mp_signature_manifest

    assert mp_signature_manifest("ABC123", "req", "1") == "id:abc123;request-id:req;ts:1;"
    sig = compute_mp_signature("s", "123", "r", "9")
    assert verify_mp_signature("s", {"x-signature": f"ts=9,v1={sig}", "x-request-id": "r"}, {"data.id": "123"})
    assert not verify_mp_signature("s", {"x-signature": f"ts=10,v1={sig}", "x-request-id": "r"}, {"data.id": "123"})
