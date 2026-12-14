"""Sistema de planos, créditos acumulativos, pacotes adicionais e consumo (preços 2026)."""
import math
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

from app.core.config import Settings, get_settings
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
    _subscribe(client, h, plan="pro")
    r = client.post(f"{API}/subscriptions/change-plan", json={"plan_id": "creator"}, headers=h).json()["subscription"]
    assert r["plan_id"] == "pro" and r["pending_plan"]["id"] == "creator"
    s = client.post(f"{API}/subscriptions/mock-charge", headers=h).json()["subscription"]
    assert s["plan_id"] == "creator" and s["monthly_credits"] == 120 and s["pending_plan"] is None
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


# ---------- consumo aprovado: clipes (mínimo) e Estúdio YouTube ----------
APPROVED = {"PRICE_CLIPS_MINIMUM": 0, "PRICE_YT_SCRIPT": 10, "PRICE_YT_VOICE_PER_MINUTE": 2, "PRICE_YT_IMAGE_SCENE": 4,
            "PRICE_YT_THUMBNAIL": 4, "PRICE_YT_METADATA": 3, "PRICE_YT_SCRIPT_TOOL": 2}
# valores distintos dos aprovados e entre si: um preço trocado ou fixo no código aparece no total
CUSTOM = {"PRICE_CLIPS_MINIMUM": 9, "PRICE_YT_SCRIPT": 13, "PRICE_YT_VOICE_PER_MINUTE": 7, "PRICE_YT_IMAGE_SCENE": 6,
          "PRICE_YT_THUMBNAIL": 11, "PRICE_YT_METADATA": 5, "PRICE_YT_SCRIPT_TOOL": 8}
PROD = f"{API}/youtube/productions"


@pytest.fixture
def fresh_prices():
    """Sem preços herdados do cache de configurações/painel de outro teste (nem deixados para o próximo)."""
    get_settings.cache_clear()
    pricing.invalidate()
    yield
    get_settings.cache_clear()
    pricing.invalidate()


def _env(monkeypatch, values):
    for k, v in values.items():
        monkeypatch.setenv(k, str(v))
    get_settings.cache_clear()
    pricing.invalidate()


def _set_admin_prices(client, values):
    _, hadm = make_user(role="admin")
    r = client.put(f"{API}/admin/pricing", json={"values": values, "reason": "Ajuste de teste"}, headers=hadm)
    assert r.status_code == 200, r.text


def _production(client, h, **kw):
    r = client.post(PROD, json={"theme": "Os mistérios de Marte", "mode": "custom", "duration_seconds": 60, **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _published(client):
    """Preços que o frontend lê, no formato das chaves de configuração."""
    t = client.get(f"{API}/credits/pricing").json()
    return {"PRICE_CLIPS_MINIMUM": t["clips"]["minimum"],
            **{k: t["youtube"][k.removeprefix("PRICE_YT_").lower()] for k in APPROVED if k.startswith("PRICE_YT_")}}


def test_approved_prices_are_the_defaults_everywhere(client, fresh_prices):
    assert {k: Settings.model_fields[k].default for k in APPROVED} == APPROVED
    assert {k: pricing.value(k) for k in APPROVED} == APPROVED
    assert _published(client) == APPROVED
    # .env.example nunca pode divergir dos padrões: copiá-lo não muda preço nenhum
    lines = (Path(__file__).parents[1] / ".env.example").read_text(encoding="utf-8").splitlines()
    example = dict(ln.split("=", 1) for ln in lines if ln.startswith("PRICE_"))
    assert set(APPROVED) <= set(example)
    assert {k: int(v) for k, v in example.items()} == {k: Settings.model_fields[k].default for k in example}


def test_price_priority_admin_over_environment_over_default(client, monkeypatch, fresh_prices):
    _env(monkeypatch, CUSTOM)
    assert _published(client) == CUSTOM  # ambiente vence o padrão
    admin = {k: v + 20 for k, v in CUSTOM.items()}
    _set_admin_prices(client, admin)
    assert _published(client) == admin  # painel vence o ambiente
    _set_admin_prices(client, {"PRICE_CLIPS_MINIMUM": 0})
    assert _published(client) == {**admin, "PRICE_CLIPS_MINIMUM": 0}  # zero do painel é um preço, não "vazio"
    _set_admin_prices(client, dict.fromkeys(CUSTOM))
    assert _published(client) == CUSTOM  # removido do painel: volta ao ambiente
    for k in CUSTOM:
        monkeypatch.delenv(k)
    get_settings.cache_clear()
    assert _published(client) == APPROVED  # sem ambiente: volta ao padrão


def _ledger(user_id):
    with SessionLocal() as db:
        return db.query(CreditTransaction).filter_by(user_id=user_id).count()


@pytest.mark.parametrize("source", ["default", "environment", "admin"])
def test_youtube_quote_equals_charge_and_retry_never_charges_twice(client, monkeypatch, fresh_prices, source):
    if source == "environment":
        _env(monkeypatch, CUSTOM)
    elif source == "admin":
        _set_admin_prices(client, CUSTOM)
    price = APPROVED if source == "default" else CUSTOM
    render = pricing.value("PRICE_YT_RENDER_PER_MINUTE")
    u, h = make_user(balance=2000)
    pid = _production(client, h)

    def step(quote_params, path, expected, body=None):
        q = client.get(f"{PROD}/{pid}/quote", params=quote_params, headers=h).json()
        assert q["credits"] == expected == sum(i["credits"] for i in q["breakdown"])
        before, key = _wallet(client, h)["balance"], {**h, "Idempotency-Key": uuid.uuid4().hex}
        job = client.post(f"{PROD}/{pid}/{path}", json=body, headers=key).json()
        assert job["status"] == "succeeded" and job["cost_credits"] == expected, job
        assert _wallet(client, h)["balance"] == before - expected and _wallet(client, h)["reserved"] == 0
        entries = _ledger(u.id)
        assert client.post(f"{PROD}/{pid}/{path}", json=body, headers=key).json()["id"] == job["id"]
        assert _wallet(client, h)["balance"] == before - expected and _ledger(u.id) == entries  # mesma chave: nada novo

    step({"step": "script"}, "script", price["PRICE_YT_SCRIPT"])
    step({"step": "tool"}, "script/tool", price["PRICE_YT_SCRIPT_TOOL"], {"action": "grammar", "instruction": ""})
    n = len(client.get(f"{PROD}/{pid}", headers=h).json()["scenes"])
    step({"step": "produce"}, "produce", n * price["PRICE_YT_IMAGE_SCENE"] + price["PRICE_YT_VOICE_PER_MINUTE"] + render)
    step({"step": "produce"}, "produce", render)  # imagens e narração prontas são reaproveitadas, sem nova cobrança
    scene = client.get(f"{PROD}/{pid}", headers=h).json()["scenes"][0]["id"]
    step({"step": "scene_image", "scene_id": scene}, f"scenes/{scene}/regenerate", price["PRICE_YT_IMAGE_SCENE"])
    step({"step": "thumbnail", "count": 3}, "thumbnails/generate", 3 * price["PRICE_YT_THUMBNAIL"], {"count": 3})
    step({"step": "metadata"}, "metadata", price["PRICE_YT_METADATA"])


@pytest.mark.parametrize("source", ["default", "admin"])
def test_youtube_estimate_matches_automatic_charge(client, fresh_prices, source):
    if source == "admin":
        _set_admin_prices(client, CUSTOM)
    p = APPROVED if source == "default" else CUSTOM
    _, h = make_user(balance=2000)
    est = client.get(f"{PROD}/estimate", params={"duration_seconds": 60}, headers=h).json()["credits"]
    assert est == (p["PRICE_YT_SCRIPT"] + 8 * p["PRICE_YT_IMAGE_SCENE"] + p["PRICE_YT_VOICE_PER_MINUTE"]
                   + pricing.value("PRICE_YT_RENDER_PER_MINUTE") + p["PRICE_YT_THUMBNAIL"] + p["PRICE_YT_METADATA"])
    pid = _production(client, h, mode="automatic")
    assert client.get(f"{PROD}/{pid}/quote", params={"step": "auto"}, headers=h).json()["credits"] == est
    for _ in range(2):  # clique repetido: um só job, uma só cobrança
        job = client.post(f"{PROD}/{pid}/auto", headers={**h, "Idempotency-Key": "auto-1"}).json()
        assert job["status"] == "succeeded" and job["cost_credits"] == est
        assert _wallet(client, h)["balance"] == 2000 - est


def test_technical_failure_refunds_exact_price_even_if_price_changes_meanwhile(client, monkeypatch, fresh_prices):
    from app.core.errors import ProviderError
    from app.providers import registry
    u, h = make_user(balance=100)
    pid = _production(client, h)
    reserved = []

    def boom(self, **kw):
        reserved.append(_wallet(client, h))
        _set_admin_prices(client, {"PRICE_YT_SCRIPT": 90})  # reajuste durante o processamento
        raise ProviderError("falha", provider="mock")

    monkeypatch.setattr(type(registry.get_llm()), "generate_youtube_script", boom)
    job = client.post(f"{PROD}/{pid}/script", headers={**h, "Idempotency-Key": "f1"}).json()
    w = _wallet(client, h)
    assert job["status"] == "failed" and job["cost_credits"] == 10
    assert reserved[0]["balance"] == 90 and reserved[0]["reserved"] == 10
    assert w["balance"] == 100 and w["reserved"] == 0
    # repetir a mesma chave depois do reajuste devolve o job original, sem nova cobrança
    assert client.post(f"{PROD}/{pid}/script", headers={**h, "Idempotency-Key": "f1"}).json()["id"] == job["id"]
    assert _wallet(client, h)["balance"] == 100


@pytest.mark.parametrize("minimum,analysis", [(0, 2), (9, 9)])
def test_clips_minimum_in_quote_and_charge(client, fresh_prices, minimum, analysis):
    if minimum:
        _set_admin_prices(client, {"PRICE_CLIPS_MINIMUM": minimum})
    _, h = make_user(balance=100)
    pid = client.post(f"{API}/projects", json={"type": "clips", "title": "Podcast"}, headers=h).json()["id"]
    mp4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2048
    assert client.post(f"{API}/clips/projects/{pid}/upload", files={"file": ("a.mp4", mp4, "video/mp4")}, headers=h).status_code == 201
    opts = {"clip_count": 3, "aspect": "9:16", "min_seconds": 10, "max_seconds": 30}
    q = client.post(f"{API}/clips/projects/{pid}/quote", json=opts, headers=h).json()
    assert q["breakdown"][0]["credits"] == analysis  # vídeo de 1 min: 2 créditos/min, ou o mínimo se for maior
    key = {**h, "Idempotency-Key": "clips-1"}
    job = client.post(f"{API}/clips/projects/{pid}/process", json=opts, headers=key).json()
    assert job["status"] == "succeeded"
    final = client.get(f"{API}/jobs/{job['id']}", headers=h).json()["result"]["final_credits"]
    assert analysis <= final <= q["credits"] and _wallet(client, h)["balance"] == 100 - final  # nunca acima do orçamento
    assert client.post(f"{API}/clips/projects/{pid}/process", json=opts, headers=key).json()["id"] == job["id"]
    assert _wallet(client, h)["balance"] == 100 - final


@pytest.mark.parametrize("source", ["default", "admin"])
def test_factory_quote_uses_same_prices_and_never_charges(client, fresh_prices, source):
    if source == "admin":
        _set_admin_prices(client, CUSTOM)
    p = APPROVED if source == "default" else CUSTOM
    _, h = make_user(balance=50)
    steps = [{"key": "script"}, {"key": "metadata"}, {"key": "thumbnail", "quantity": 2}, {"key": "narration", "minutes": 2.5},
             {"key": "images", "quantity": 5}]
    r = client.post(f"{API}/credits/factory-quote", headers=h, json={"steps": steps}).json()
    assert [i["credits"] for i in r["items"]] == [p["PRICE_YT_SCRIPT"], p["PRICE_YT_METADATA"], 2 * p["PRICE_YT_THUMBNAIL"],
                                                  3 * p["PRICE_YT_VOICE_PER_MINUTE"], 5 * p["PRICE_YT_IMAGE_SCENE"]]
    assert r["total"] == sum(i["credits"] for i in r["items"])
    reused = client.post(f"{API}/credits/factory-quote", headers=h, json={"steps": [{**s, "reuse": True} for s in steps]}).json()
    assert reused["total"] == 0
    assert _wallet(client, h)["balance"] == 50
