"""Permissões por plano, tolerância de pagamento, upgrade proporcional e downgrade por data (sem rede, provedor mock)."""
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.core.db import SessionLocal
from app.core.errors import Forbidden
from app.models import (AdminAuditLog, AppSetting, CreditReservation, GenerationJob, Payment, Subscription,
                        SubscriptionChange, utcnow)
from app.services import credits, entitlements, payments, pricing, subscriptions
from tests.conftest import make_user

API = "/api/v1"
ALL = set(entitlements.TOOLS)
FREE = {"clips", "youtube_basic"}
# Planos de TESTE (valores fictícios, só para os testes; nada é cadastrado na configuração real).
TEST_PLANS = [
    {"id": "creator", "name": "Creator", "monthly_credits": 120, "price_cents": 2990, "annual_price_cents": 30498, "legacy": True},
    {"id": "pro", "name": "Pro", "monthly_credits": 300, "price_cents": 5990, "annual_price_cents": 61098, "legacy": True},
    {"id": "t_clips", "name": "T Clips", "monthly_credits": 100, "price_cents": 1990, "tools": ["clips"]},
    {"id": "t_3d", "name": "T 3D", "monthly_credits": 100, "price_cents": 1990, "tools": ["stories", "characters"]},
    {"id": "t_yt", "name": "T YouTube", "monthly_credits": 150, "price_cents": 2490,
     "tools": ["youtube_basic", "youtube_pro", "batch"]},
    {"id": "t_all", "name": "T All", "monthly_credits": 400, "price_cents": 6990, "annual_price_cents": 69900,
     "tools": list(entitlements.TOOLS)},
]


def _setting(key, value):
    with SessionLocal() as db:
        row = db.get(AppSetting, key)
        if row:
            row.value = value
        else:
            db.add(AppSetting(key=key, value=value))
        db.commit()
    pricing.invalidate()


@pytest.fixture
def enforced():
    _setting("PLANS", TEST_PLANS)
    _setting("PLAN_ACCESS_ENFORCED", 1)
    yield
    pricing.invalidate()


def _sub(user_id, plan_id="t_clips", end_in=timedelta(days=20), status="active", cycle="monthly", amount=None,
         monthly=None, cancel=False):
    plan = next(p for p in TEST_PLANS if p["id"] == plan_id)
    with SessionLocal() as db:
        s = Subscription(user_id=user_id, plan_id=plan_id, status=status, provider="mock", billing_cycle=cycle,
                         monthly_credits=monthly or plan["monthly_credits"],
                         amount_cents=amount or (plan["annual_price_cents"] if cycle == "annual" else plan["price_cents"]),
                         current_period_end=utcnow() + end_in if end_in is not None else None, started_at=utcnow(),
                         is_test=True, cancel_at_period_end=cancel, provider_subscription_id=f"mock-sub-{user_id.hex[:8]}")
        db.add(s)
        db.commit()
        return s.id


def _tools(u):
    with SessionLocal() as db:
        return entitlements.resolve(db, db.merge(u))


def _check(u, job_type):
    with SessionLocal() as db:
        entitlements.check_job(db, db.merge(u), job_type)


# ---------- permissões ----------
def test_disabled_by_default_keeps_everything_open(client):
    u, h = make_user()
    a = client.get(f"{API}/access", headers=h).json()
    assert a["enforced"] is False and set(a["tools"]) == ALL and a["can_generate"]
    _check(u, "story_generate")  # nada bloqueado com a verificação desligada


@pytest.mark.parametrize("plan_id, allowed", [
    (None, FREE), ("t_clips", FREE | {"clips"}), ("t_3d", FREE | {"stories", "characters"}),
    ("t_yt", FREE | {"youtube_pro", "batch"}), ("t_all", ALL), ("creator", ALL), ("pro", ALL),
])
def test_each_plan_against_each_job_type(enforced, plan_id, allowed):
    u, _ = make_user()
    if plan_id:
        _sub(u.id, plan_id)
    assert _tools(u)["tools"] == allowed
    for job_type, tool in entitlements.JOB_TOOL.items():
        if tool in allowed:
            _check(u, job_type)
        else:
            with pytest.raises(entitlements.PlanRequired):
                _check(u, job_type)
    with pytest.raises(Forbidden):  # tipo sem mapeamento nunca é liberado por omissão
        _check(u, "tipo_novo")


def test_denied_generation_creates_no_job_or_reservation(client, enforced):
    u, h = make_user(balance=200)
    pid = client.post(f"{API}/projects", json={"type": "stories", "title": "x"}, headers=h).json()["id"]
    r = client.post(f"{API}/stories/projects/{pid}/script", headers=h,
                    json={"prompt": "Uma história de teste longa o bastante", "duration_seconds": 60, "style": "anime",
                          "aspect": "9:16", "language": "pt-BR", "character_ids": []})
    assert r.status_code == 403 and r.json()["code"] == "plan_required" and r.json()["tool"] == "stories"
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(GenerationJob)) == 0
        assert db.scalar(select(func.count()).select_from(CreditReservation)) == 0
        w = credits.get_wallet(db, u.id)
        assert (w.balance, w.reserved) == (200, 0)


def test_routes_without_jobs_are_also_protected(client, enforced):
    _, h = make_user()
    assert client.post(f"{API}/characters", json={"name": "Ana", "description": "Uma personagem de teste"},
                       headers=h).json()["code"] == "plan_required"
    assert client.post(f"{API}/youtube/batches", json={"name": "Lote", "items": []}, headers=h).status_code == 403
    assert client.post(f"{API}/youtube/publications", json={"project_id": "00000000-0000-0000-0000-000000000000"},
                       headers=h).status_code == 403
    assert client.get(f"{API}/projects", headers=h).status_code == 200  # leitura continua liberada


def test_legacy_subscriber_keeps_full_access_until_end_of_paid_period(enforced):
    u, _ = make_user()
    _sub(u.id, "creator", end_in=timedelta(days=2), cancel=True)
    assert _tools(u)["tools"] == ALL
    with SessionLocal() as db:
        s = db.scalar(select(Subscription).where(Subscription.user_id == u.id))
        s.current_period_end = utcnow() - timedelta(seconds=1)
        db.commit()
    assert _tools(u)["tools"] == FREE  # cancelado e vencido: volta ao gratuito


def test_subscription_counts_only_after_first_payment(enforced):
    u, _ = make_user()
    _sub(u.id, "t_all", end_in=None)  # autorizada, mas sem cobrança confirmada
    assert _tools(u)["tools"] == FREE and _tools(u)["state"] == "free"


# ---------- tolerância de 3 dias ----------
def test_grace_period_then_block_then_restore(client, enforced):
    u, h = make_user()
    _sub(u.id, "t_all", end_in=-(timedelta(days=3) - timedelta(minutes=1)))
    assert _tools(u)["state"] == "grace"
    _check(u, "story_generate")
    with SessionLocal() as db:
        s = db.scalar(select(Subscription).where(Subscription.user_id == u.id))
        s.current_period_end = utcnow() - timedelta(days=3, seconds=1)
        db.commit()
    assert _tools(u)["state"] == "blocked"
    for t in ("clips_process", "story_generate", "yt_script"):  # bloqueia qualquer gasto, inclusive as gratuitas
        with pytest.raises(entitlements.PaymentOverdue):
            _check(u, t)
    a = client.get(f"{API}/access", headers=h).json()
    assert a["state"] == "blocked" and a["can_generate"] is False and a["grace_until"]
    assert client.get(f"{API}/projects", headers=h).status_code == 200
    # pagamento confirmado: acesso volta sozinho (período ancorado no vencimento)
    due = (utcnow() - timedelta(days=4)).date()
    provider = subscriptions.registry.get_payment()
    with SessionLocal() as db:
        s = db.scalar(select(Subscription).where(Subscription.user_id == u.id))
        cid = provider.add_charge(s.provider_subscription_id, s.amount_cents, due_date=due.isoformat())
        subscriptions.apply_charge(db, provider.get_subscription_charge(cid), "test")
        s = db.scalar(select(Subscription).where(Subscription.user_id == u.id))
        assert subscriptions._aware(s.current_period_end) == datetime(due.year, due.month, due.day, tzinfo=UTC).replace(
            month=due.month % 12 + 1, year=due.year + (due.month == 12))
    assert _tools(u)["state"] == "ok"


def test_overdue_notifications_once_per_stage(enforced):
    u, _ = make_user()
    _sub(u.id, "t_all", end_in=-timedelta(days=4))
    with SessionLocal() as db:
        assert subscriptions.notify_overdue(db) == 1
        db.commit()
        subscriptions.notify_overdue(db)
        db.commit()
        from app.models import Notification
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == u.id)) == 1


# ---------- upgrade proporcional ----------
def test_upgrade_terms_formula_monthly_minimum_and_annual(monkeypatch, enforced):
    now = datetime(2028, 3, 1, 12, tzinfo=UTC)
    monkeypatch.setattr(subscriptions, "utcnow", lambda: now)
    s = Subscription(plan_id="t_clips", billing_cycle="monthly", amount_cents=1990, monthly_credits=100,
                     current_period_end=datetime(2028, 3, 16, 12, tzinfo=UTC))
    t = subscriptions.upgrade_terms(None, s, pricing.get_plan("t_all"))
    total = (datetime(2028, 3, 16, tzinfo=UTC) - datetime(2028, 2, 16, tzinfo=UTC)).days  # 29 (bissexto)
    assert (t["days_left"], t["days_total"]) == (15, total)
    assert t["amount_cents"] == round((6990 - 1990) * 15 / total) and not t["minimum_applied"]
    assert t["credits_now"] == 300 * 15 // total and t["next_amount_cents"] == 6990
    s.current_period_end = now + timedelta(days=1, hours=1)
    t = subscriptions.upgrade_terms(None, s, pricing.get_plan("t_yt"))
    assert t["prorated_cents"] < 500 and t["amount_cents"] == 500 and t["minimum_applied"]  # mínimo configurável
    with pytest.raises(subscriptions.Conflict):
        subscriptions.upgrade_terms(None, s, pricing.get_plan("t_3d"))  # mesmo preço: não é upgrade
    s.current_period_end = now + timedelta(hours=5)
    with pytest.raises(subscriptions.Conflict):
        subscriptions.upgrade_terms(None, s, pricing.get_plan("t_all"))  # renova em menos de 1 dia


def test_upgrade_annual_schedules_remaining_monthly_differences(monkeypatch, enforced):
    u, _ = make_user()
    sid = _sub(u.id, "creator", cycle="annual", end_in=timedelta(days=200))
    with SessionLocal() as db:
        s = db.get(Subscription, sid)
        approved = subscriptions._aware(s.current_period_end) - timedelta(days=365)
        db.add(Payment(user_id=u.id, provider="mock", method="subscription", package_id="creator", credits=1440,
                       amount_cents=30498, status="approved", idempotency_key="a1", events=[], subscription_id=sid,
                       billing_cycle="annual", approved_at=approved))
        db.commit()
        t = subscriptions.upgrade_terms(db, s, pricing.get_plan("t_all"))
    assert t["amount_cents"] == round((69900 - 30498) * t["days_left"] / t["days_total"])
    assert t["monthly_credit_diff"] == 280 and 5 <= len(t["schedule"]) <= 7  # liberações futuras dentro do ano pago


def _mock_subscribe(client, h, plan="t_clips"):
    r = client.post(f"{API}/subscriptions", json={"plan_id": plan, "billing_cycle": "monthly"}, headers=h)
    assert r.status_code == 201, r.text
    return client.post(f"{API}/subscriptions/mock-charge", headers=h).json()["subscription"]


def test_upgrade_only_after_confirmed_payment_and_once(client, enforced):
    u, h = make_user()
    _mock_subscribe(client, h, "t_clips")
    assert _tools(u)["tools"] == FREE | {"clips"}
    assert client.post(f"{API}/subscriptions/change-plan", json={"plan_id": "t_all"}, headers=h).json()["code"] == "upgrade_required"
    q = client.get(f"{API}/subscriptions/upgrade-quote?plan_id=t_all", headers=h).json()
    r = client.post(f"{API}/subscriptions/upgrade", json={"plan_id": "t_all"}, headers=h).json()["subscription"]
    again = client.post(f"{API}/subscriptions/upgrade", json={"plan_id": "t_all"}, headers=h).json()["subscription"]
    assert r["plan_id"] == "t_clips" and r["pending_upgrade"]["payment_id"] == again["pending_upgrade"]["payment_id"]
    assert client.post(f"{API}/subscriptions/upgrade", json={"plan_id": "t_yt"}, headers=h).json()["code"] == "upgrade_pending"
    assert _tools(u)["tools"] == FREE | {"clips"}  # nada liberado antes da confirmação
    before = client.get(f"{API}/credits/wallet", headers=h).json()["balance"]
    pid = r["pending_upgrade"]["payment_id"]
    assert client.post(f"{API}/payments/{pid}/mock-approve", headers=h).status_code == 200
    assert client.post(f"{API}/payments/{pid}/mock-approve", headers=h).status_code == 200  # repetição
    s = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]
    assert (s["plan_id"], s["amount_cents"], s["monthly_credits"], s["pending_upgrade"]) == ("t_all", 6990, 400, None)
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == before + q["credits_now"]
    assert _tools(u)["tools"] == ALL
    provider = subscriptions.registry.get_payment()
    with SessionLocal() as db:
        sub = db.scalar(select(Subscription).where(Subscription.user_id == u.id))
        assert provider._subs[sub.provider_subscription_id]["amount_cents"] == 6990  # próximas cobranças no novo valor
        ch = db.scalar(select(SubscriptionChange))
        assert ch.status == "applied" and ch.provider_synced and ch.amount_cents == q["amount_cents"]
        p = db.get(Payment, ch.payment_id)
        assert (p.method, p.amount_cents, p.status) == ("upgrade", q["amount_cents"], "approved")


def test_rejected_upgrade_changes_nothing(client, enforced):
    u, h = make_user()
    _mock_subscribe(client, h, "t_clips")
    pid = client.post(f"{API}/subscriptions/upgrade", json={"plan_id": "t_all"}, headers=h).json()["subscription"]["pending_upgrade"]["payment_id"]
    with SessionLocal() as db:
        p = db.get(Payment, uuid.UUID(pid))
        payments.apply_status(db, p, "rejected", None, "OVERDUE", "test")
        db.commit()
        assert db.scalar(select(SubscriptionChange)).status == "canceled"
    s = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]
    assert s["plan_id"] == "t_clips" and s["pending_upgrade"] is None
    # nova tentativa permitida depois da recusa
    assert client.post(f"{API}/subscriptions/upgrade", json={"plan_id": "t_all"}, headers=h).status_code == 201


def test_upgrade_paid_after_cancel_is_not_applied_and_flagged(client, enforced):
    u, h = make_user()
    _mock_subscribe(client, h, "t_clips")
    pid = client.post(f"{API}/subscriptions/upgrade", json={"plan_id": "t_all"}, headers=h).json()["subscription"]["pending_upgrade"]["payment_id"]
    client.post(f"{API}/subscriptions/cancel", headers=h)
    before = client.get(f"{API}/credits/wallet", headers=h).json()["balance"]
    client.post(f"{API}/payments/{pid}/mock-approve", headers=h)
    s = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]
    assert s["plan_id"] == "t_clips" and client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == before
    with SessionLocal() as db:
        assert db.scalar(select(SubscriptionChange)).status == "stale"
        assert db.scalar(select(AdminAuditLog).where(AdminAuditLog.action == "subscription.upgrade_stale"))


def test_refunded_upgrade_reverts_plan_and_credits(client, enforced):
    u, h = make_user()
    _mock_subscribe(client, h, "t_clips")
    base = client.get(f"{API}/credits/wallet", headers=h).json()["balance"]
    pid = client.post(f"{API}/subscriptions/upgrade", json={"plan_id": "t_all"}, headers=h).json()["subscription"]["pending_upgrade"]["payment_id"]
    client.post(f"{API}/payments/{pid}/mock-approve", headers=h)
    with SessionLocal() as db:
        p = db.get(Payment, uuid.UUID(pid))
        payments.apply_status(db, p, "refunded", None, "REFUNDED", "test")
        db.commit()
        assert db.scalar(select(SubscriptionChange)).status == "reverted"
    s = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]
    assert (s["plan_id"], s["amount_cents"]) == ("t_clips", 1990)
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == base
    assert _tools(u)["tools"] == FREE | {"clips"}


def test_provider_sync_failure_keeps_paid_upgrade_and_retries(client, enforced, monkeypatch):
    u, h = make_user()
    _mock_subscribe(client, h, "t_clips")
    pid = client.post(f"{API}/subscriptions/upgrade", json={"plan_id": "t_all"}, headers=h).json()["subscription"]["pending_upgrade"]["payment_id"]
    provider = subscriptions.registry.get_payment()

    def boom(*a, **k):
        raise RuntimeError("indisponível")
    monkeypatch.setattr(type(provider), "update_subscription_amount", boom)
    client.post(f"{API}/payments/{pid}/mock-approve", headers=h)
    assert client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]["plan_id"] == "t_all"
    monkeypatch.undo()
    _setting("PLANS", TEST_PLANS)
    _setting("PLAN_ACCESS_ENFORCED", 1)
    with SessionLocal() as db:
        assert db.scalar(select(SubscriptionChange)).provider_synced is False
        assert subscriptions.sync_pending_changes(db) == 1
        db.commit()
        assert db.scalar(select(SubscriptionChange)).provider_synced is True


def test_annual_upgrade_cycle_grants_are_released_once(enforced):
    u, _ = make_user()
    with SessionLocal() as db:
        sid = _sub(u.id, "creator", cycle="annual")
        p = Payment(user_id=u.id, provider="mock", method="upgrade", package_id="t_all", credits=0, amount_cents=900,
                    status="approved", idempotency_key="up1", events=[], subscription_id=sid, billing_cycle="annual")
        db.add(p)
        db.flush()
        past = [(utcnow() - timedelta(days=d)).isoformat() for d in (40, 10)]
        ch = SubscriptionChange(subscription_id=sid, user_id=u.id, from_plan_id="creator", to_plan_id="t_all",
                                billing_cycle="annual", from_amount_cents=30498, from_monthly_credits=120,
                                to_amount_cents=69900, to_monthly_credits=400, amount_cents=900, credits_now=0,
                                monthly_credit_diff=280, schedule=[*past, (utcnow() + timedelta(days=20)).isoformat()],
                                period_end=utcnow() + timedelta(days=200), payment_id=p.id, status="applied", events=[])
        db.add(ch)
        db.commit()
        assert subscriptions.grant_due(db, user_id=u.id) == 560
        db.commit()
        assert subscriptions.grant_due(db, user_id=u.id) == 0
        db.commit()
        assert credits.get_wallet(db, u.id).balance == 560


# ---------- downgrade por data ----------
def test_downgrade_same_price_applies_by_due_date(enforced):
    u, _ = make_user()
    sid = _sub(u.id, "t_clips", end_in=timedelta(days=10))
    with SessionLocal() as db:
        user = db.merge(u)
        subscriptions.change_plan(db, user, "t_3d")  # mesmo preço: agendado, nunca identificado pelo valor
        provider = subscriptions.registry.get_payment()
        s = db.get(Subscription, sid)
        end = subscriptions._aware(s.current_period_end)
        early = provider.add_charge(s.provider_subscription_id, 1990, status="pending",
                                    due_date=(end - timedelta(days=20)).date().isoformat())
        subscriptions.apply_charge(db, provider.get_subscription_charge(early), "test")
        assert db.get(Subscription, sid).plan_id == "t_clips"  # cobrança do período atual: troca ainda não vale
        nxt = provider.add_charge(s.provider_subscription_id, 1990, due_date=end.date().isoformat())
        subscriptions.apply_charge(db, provider.get_subscription_charge(nxt), "test")
        s = db.get(Subscription, sid)
        assert s.plan_id == "t_3d" and s.pending_plan_id is None and s.pending_plan_effective_at is None


# ---------- administração ----------
def test_admin_cannot_remove_plan_with_subscribers(client, enforced):
    u, _ = make_user()
    _sub(u.id, "t_yt")
    _, ha = make_user(role="admin")
    keep = [p for p in TEST_PLANS if p["id"] != "t_yt"]
    r = client.put(f"{API}/admin/pricing", json={"plans": keep, "reason": "remover plano"}, headers=ha)
    assert r.status_code == 422 and "t_yt" in r.json()["detail"]
    deactivated = [{**p, "active": p["id"] != "t_yt"} for p in TEST_PLANS]
    assert client.put(f"{API}/admin/pricing", json={"plans": deactivated, "reason": "desativar plano"}, headers=ha).status_code == 200
    assert _tools(u)["tools"] == FREE | {"youtube_basic", "youtube_pro", "batch"}  # assinante mantém o plano desativado
    assert "t_yt" not in {p["id"] for p in client.get(f"{API}/subscriptions/plans").json()}


def test_due_date_parsing():
    assert subscriptions._parse_date("2027-01-31") == date(2027, 1, 31)
    assert subscriptions._parse_date(None) is None and subscriptions._parse_date("x") is None


def test_legacy_plans_are_flagged_for_the_admin_editor(client):
    plans = {p["id"]: p for p in client.get(f"{API}/subscriptions/plans").json()}
    assert all(plans[i]["legacy"] and plans[i]["tools"] == [] for i in ("creator", "pro", "studio", "agency"))
