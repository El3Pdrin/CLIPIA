"""Sistema de planos, créditos acumulativos, pacotes adicionais e consumo (preços 2026)."""
import math
import uuid
from datetime import timedelta

import pytest

from app.core.db import SessionLocal
from app.models import CreditLot, CreditTransaction, Payment, User, utcnow
from app.services import cost_engine, credits, pricing
from app.core.errors import InsufficientCredits
from tests.conftest import make_user

API = "/api/v1"


def _wallet(client, h):
    return client.get(f"{API}/credits/wallet", headers=h).json()


def _subscribe(client, h, plan="creator", cycle="monthly"):
    r = client.post(f"{API}/subscriptions", json={"plan_id": plan, "billing_cycle": cycle}, headers=h)
    assert r.status_code == 201, r.text
    r = client.post(f"{API}/subscriptions/mock-charge", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["subscription"]


def test_plans_prices_annual_and_free_plan(client):
    plans = {p["id"]: p for p in client.get(f"{API}/subscriptions/plans").json()}
    assert [(k, p["price_cents"], p["monthly_credits"]) for k, p in plans.items()] == [
        ("creator", 2990, 120), ("pro", 5990, 300), ("studio", 11990, 700), ("agency", 24990, 1600)]
    assert [p["annual_price_cents"] for p in plans.values()] == [30498, 61098, 122298, 254898]
    assert all(round(p["annual_price_cents"] / (p["price_cents"] * 12), 2) == 0.85 for p in plans.values())
    assert [k for k, p in plans.items() if p["recommended"]] == ["pro"]
    assert all(p["annual_savings_cents"] == p["price_cents"] * 12 - p["annual_price_cents"] for p in plans.values())
    free = client.get(f"{API}/subscriptions/free-plan").json()
    assert free["price_cents"] == 0 and free["welcome_credits"] == 30
    pk = client.get(f"{API}/credits/packages").json()
    assert [(p["credits"], p["price_cents"]) for p in pk] == [(100, 2490), (250, 5490), (600, 11990), (1500, 24990)]
    assert all(p["price_per_credit_cents"] > 0 for p in pk)


def test_welcome_credits_granted_once(client):
    body = {"email": "boasvindas@test.com", "password": "senha1234", "name": "Bia", "accept_terms": True}
    r = client.post(f"{API}/auth/register", json=body)
    assert r.status_code == 201 and r.json()["user"]["balance"] == 0  # só após confirmar o e-mail
    from app.api.auth import _grant_welcome

    with SessionLocal() as db:
        u = db.query(User).filter_by(email="boasvindas@test.com").one()
        _grant_welcome(db, u)
        db.commit()
        _grant_welcome(db, u)  # segunda tentativa (ex.: conta recriada com o mesmo e-mail) não credita de novo
        db.commit()
        assert credits.get_wallet(db, u.id).balance == 30
        assert db.query(CreditTransaction).filter_by(user_id=u.id, type="welcome").count() == 1
        assert db.query(CreditLot).filter_by(user_id=u.id, source="welcome").one().remaining == 30


def test_monthly_subscription_credits_accumulate(client):
    _, h = make_user()
    _subscribe(client, h)
    w = _wallet(client, h)
    assert w["balance"] == 120 and w["breakdown"]["subscription"] == 120
    client.post(f"{API}/subscriptions/mock-charge", headers=h)  # renovação: soma ao saldo anterior
    w = _wallet(client, h)
    assert w["balance"] == 240 and w["breakdown"]["subscription"] == 240
    ent = client.get(f"{API}/credits/transactions", params={"kind": "entradas"}, headers=h).json()["items"]
    assert sum(1 for t in ent if t["type"] == "subscription") == 2


def test_annual_subscription_charges_once_and_releases_monthly(client):
    u, h = make_user()
    sub = _subscribe(client, h, plan="pro", cycle="annual")
    assert sub["billing_cycle"] == "annual" and sub["amount_cents"] == 61098
    assert _wallet(client, h)["balance"] == 300  # só o 1º ciclo é liberado na hora
    with SessionLocal() as db:
        p = db.query(Payment).filter_by(user_id=u.id, billing_cycle="annual").one()
        assert p.amount_cents == 61098 and p.credits == 3600
        p.approved_at = utcnow() - timedelta(days=65)  # simula 2 meses depois
        db.commit()
    assert _wallet(client, h)["balance"] == 900  # ciclos 1 e 2 liberados
    assert _wallet(client, h)["balance"] == 900  # idempotente


def test_addon_requires_active_subscription(client):
    _, h = make_user()
    r = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix"}, headers=h)
    assert r.status_code == 409
    _, h2 = make_user(subscriber=True)
    p = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix"}, headers=h2).json()
    assert _wallet(client, h2)["balance"] == 0  # nada antes da confirmação do pagamento
    client.post(f"{API}/payments/{p['id']}/mock-approve", headers=h2)
    client.post(f"{API}/payments/{p['id']}/mock-approve", headers=h2)  # duplicado
    w = _wallet(client, h2)
    assert w["balance"] == 100 and w["breakdown"]["addon"] == 100


def test_consumption_order_expiring_first_and_no_negative_balance():
    u, _ = make_user()
    with SessionLocal() as db:
        credits.add_credits(db, user_id=u.id, amount=50, key="t:addon", type_="purchase", source="addon", description="pacote")
        credits.add_credits(db, user_id=u.id, amount=20, key="t:welcome", type_="welcome", source="welcome",
                            expires_at=utcnow() + timedelta(days=5), description="boas-vindas")
        credits.add_credits(db, user_id=u.id, amount=10, key="t:sub", type_="subscription", source="subscription",
                            expires_at=utcnow() + timedelta(days=2), description="assinatura")
        credits.debit_credits(db, user_id=u.id, amount=25, key="t:use", type_="capture", description="uso")
        lots = {lt.source: lt.remaining for lt in db.query(CreditLot).filter_by(user_id=u.id)}
        assert lots == {"subscription": 0, "welcome": 5, "addon": 50}  # vence antes = consumido antes; sem validade por último
        with pytest.raises(InsufficientCredits):
            credits.debit_credits(db, user_id=u.id, amount=56, key="t:too-much", type_="capture", description="uso")
        db.commit()
        assert credits.get_wallet(db, u.id).balance == 55
        assert sum(lt.remaining for lt in db.query(CreditLot).filter_by(user_id=u.id)) == 55


def test_expired_lot_leaves_balance():
    u, _ = make_user()
    with SessionLocal() as db:
        credits.add_credits(db, user_id=u.id, amount=15, key="t:old", type_="admin_adjust", source="admin",
                            expires_at=utcnow() - timedelta(seconds=1), description="vencido")
        credits.expire_lots(db, u.id)
        credits.expire_lots(db, u.id)  # idempotente
        db.commit()
        assert credits.get_wallet(db, u.id).balance == 0
        assert db.query(CreditTransaction).filter_by(user_id=u.id, type="expire").count() == 1


def test_partial_capture_returns_difference_and_no_double_refund():
    from app.models import GenerationJob, VideoProject

    u, _ = make_user(balance=50)
    j1, j2 = uuid.uuid4(), uuid.uuid4()
    with SessionLocal() as db:
        p = VideoProject(user_id=u.id, type="clips", title="t")
        db.add(p)
        db.flush()
        for j, c in ((j1, 13), (j2, 5)):
            db.add(GenerationJob(id=j, user_id=u.id, project_id=p.id, type="clips_process", status="running", cost_credits=c,
                                 params={}, idempotency_key=f"k{c}"))
        db.commit()
        credits.reserve(db, user_id=u.id, job_id=j1, amount=13, description="cortes")
        credits.reserve(db, user_id=u.id, job_id=j2, amount=5, description="cortes")
        credits.capture(db, job_id=j1, final_amount=9)   # custo real menor: devolve 4
        credits.capture(db, job_id=j2, final_amount=99)  # nunca acima do orçamento aprovado
        db.commit()
        w = credits.get_wallet(db, u.id)
        assert (w.balance, w.reserved) == (50 - 9 - 5, 0)
        assert credits.refund(db, job_id=j1, reason="falha técnica")
        assert not credits.refund(db, job_id=j1, reason="de novo")
        db.commit()
        assert credits.get_wallet(db, u.id).balance == 45
        assert sum(lt.remaining for lt in db.query(CreditLot).filter_by(user_id=u.id)) == 45


def test_cancel_informs_policy_and_change_plan_on_next_charge(client):
    _, h = make_user()
    _subscribe(client, h, plan="creator")
    r = client.post(f"{API}/subscriptions/change-plan", json={"plan_id": "pro"}, headers=h).json()["subscription"]
    assert r["plan_id"] == "creator" and r["pending_plan"]["id"] == "pro"
    s = client.post(f"{API}/subscriptions/mock-charge", headers=h).json()["subscription"]
    assert s["plan_id"] == "pro" and s["monthly_credits"] == 300 and s["pending_plan"] is None
    assert _wallet(client, h)["balance"] == 120 + 300
    c = client.post(f"{API}/subscriptions/cancel", headers=h).json()["subscription"]
    assert c["cancel_at_period_end"] and c["after_end_policy"]
    assert _wallet(client, h)["balance"] == 420  # saldo preservado até o fim do período


def test_clips_breakdown_items():
    items = pricing.clips_breakdown(source_seconds=600, clip_count=5, max_seconds=60, captions=True, aspect="9:16",
                                    source_width=1920, source_height=1080, custom_captions=True)
    got = {i["key"]: i["credits"] for i in items}
    assert got == {"analysis": 20, "cuts": 10, "captions": 5, "custom_captions": 10, "resize": 5, "export": 0}
    same = pricing.clips_breakdown(source_seconds=60, clip_count=2, cut_seconds=[20, 25], aspect="16:9",
                                   source_width=1920, source_height=1080, captions=False)
    assert {i["key"]: i["credits"] for i in same} == {"analysis": 2, "cuts": 4, "export": 0}


def test_story_estimate_table_fallback_then_variable_with_margin(client):
    est = cost_engine.story_estimate(duration_seconds=60, scenes=6)
    assert est["mode"] == "table" and est["credits"] == pricing.story_cost(60) and est["pending_reason"]
    _, hadm = make_user(role="admin")
    r = client.put(f"{API}/admin/pricing", json={
        "model_costs": [{"id": "img-anim-1", "provider": "teste", "model": "m1", "image_cents": 4, "animation_second_cents": 2,
                         "tts_minute_cents": 10, "render_minute_cents": 5}],
        "story_cost_model": "img-anim-1", "reason": "Custos informados pelo provedor"}, headers=hadm)
    assert r.status_code == 200, r.text
    pricing.invalidate()
    est = cost_engine.story_estimate(duration_seconds=60, scenes=6)
    assert est["mode"] == "variable"
    expected = math.ceil(est["estimated_cost_cents"] / (cost_engine.revenue_per_credit_cents() * (1 - 0.60)))
    assert est["credits"] == expected
    assert cost_engine.final_credits(mode="variable", reserved=est["credits"], provider_cost_cents=10 ** 6) == est["credits"]
    assert cost_engine.final_credits(mode="table", reserved=10, provider_cost_cents=5) is None
    # custos internos não aparecem nas rotas públicas
    assert "model_costs" not in client.get(f"{API}/credits/pricing").text


def test_factory_quote_reuses_existing_steps(client):
    _, h = make_user()
    r = client.post(f"{API}/credits/factory-quote", headers=h, json={"steps": [
        {"key": "script"}, {"key": "metadata", "reuse": True}, {"key": "thumbnail", "quantity": 1},
        {"key": "narration", "minutes": 2.5}, {"key": "subtitles", "minutes": 3}]}).json()
    assert [i["credits"] for i in r["items"]] == [10, 0, 4, 6, 3] and r["total"] == 23
    assert _wallet(client, h)["balance"] == 0  # orçamento não cobra
    assert client.post(f"{API}/credits/factory-quote", headers=h, json={"steps": [{"key": "hack"}]}).status_code == 422


def test_admin_finance_and_permissions(client):
    _, h = make_user()
    _, hadm = make_user(role="admin")
    for path in ("/admin/finance", "/admin/pricing"):
        assert client.get(f"{API}{path}", headers=h).status_code == 403
    assert client.put(f"{API}/admin/pricing", json={"values": {"TARGET_MARGIN_PERCENT": 10}, "reason": "tentativa"},
                      headers=h).status_code == 403
    f = client.get(f"{API}/admin/finance", headers=hadm).json()
    for k in ("mrr_cents", "annual_revenue_cents", "addon_revenue_cents", "subscribers_by_plan", "api_cost_cents",
              "credits_granted", "credits_consumed", "credits_refunded", "credits_expired", "revenue_per_credit_cents"):
        assert k in f
    bad = client.put(f"{API}/admin/pricing", headers=hadm, json={"story_cost_model": "nao-existe", "reason": "modelo inválido"})
    assert bad.status_code == 422
