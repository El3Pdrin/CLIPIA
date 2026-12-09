"""Alertas inteligentes de créditos: 20% / 10% / 0% dos créditos de referência do plano, 1x por nível e ciclo."""
import uuid

from app.core.db import SessionLocal
from app.models import GenerationJob, Notification, VideoProject
from app.services import credit_alerts, credits
from tests.conftest import make_user

API = "/api/v1"


def _subscribe(client, h, plan="creator"):
    assert client.post(f"{API}/subscriptions", json={"plan_id": plan, "billing_cycle": "monthly"}, headers=h).status_code == 201
    assert client.post(f"{API}/subscriptions/mock-charge", headers=h).status_code == 200


def _job(db, user_id, cost):
    pr = db.query(VideoProject).filter_by(user_id=user_id).first()
    if pr is None:
        pr = VideoProject(user_id=user_id, type="clips", title="t")
        db.add(pr)
        db.flush()
    j = uuid.uuid4()
    db.add(GenerationJob(id=j, user_id=user_id, project_id=pr.id, type="clips_process", status="running",
                         cost_credits=cost, params={}, idempotency_key=f"k-{j.hex}"))
    db.commit()
    return j


def _use(user_id, amount):
    """Consumo confirmado de uma ferramenta: reserva + captura (fluxo real das gerações)."""
    with SessionLocal() as db:
        j = _job(db, user_id, amount)
        credits.reserve(db, user_id=user_id, job_id=j, amount=amount, description="uso")
        credits.capture(db, job_id=j)
        db.commit()


def _wallet(client, h):
    return client.get(f"{API}/credits/wallet", headers=h).json()


def _alerts(user_id):
    with SessionLocal() as db:
        return [(n.title, n.link) for n in db.query(Notification).filter_by(user_id=user_id, kind="credits_low")
                .order_by(Notification.created_at)]


def test_levels_20_10_0_fire_once_each_and_not_above_limits(client):
    u, h = make_user()
    _subscribe(client, h)  # Creator: 120 créditos de referência
    w = _wallet(client, h)
    assert w["usage"]["reference"] == 120 and w["usage"]["level"] is None and _alerts(u.id) == []

    _use(u.id, 95)  # 25 restantes (20,8%): acima do limite de 20%
    assert _wallet(client, h)["usage"]["level"] is None and _alerts(u.id) == []

    _use(u.id, 1)  # 24 = 20%
    w = _wallet(client, h)
    assert w["usage"]["level"] == 20 and w["usage"]["alerts_sent"] == [20]
    assert w["usage"]["consumed"] == 96 and w["usage"]["consumed_percent"] == 80 and w["usage"]["remaining_percent"] == 20
    assert _alerts(u.id) == [("Seus créditos estão acabando!", "/app/creditos#pacotes")]
    _wallet(client, h)
    _wallet(client, h)  # atualizações da página não repetem
    assert len(_alerts(u.id)) == 1

    _use(u.id, 12)  # 12 = 10%
    assert _wallet(client, h)["usage"]["level"] == 10
    assert [t for t, _ in _alerts(u.id)][-1] == "Atenção! Você está com poucos créditos disponíveis."

    _use(u.id, 12)  # 0
    w = _wallet(client, h)
    assert w["balance"] == 0 and w["usage"]["level"] == 0 and w["usage"]["alerts_sent"] == [0, 10, 20]
    assert [t for t, _ in _alerts(u.id)][-1] == "Seus créditos acabaram!"
    _wallet(client, h)
    assert len(_alerts(u.id)) == 3


def test_new_cycle_allows_alerts_again_and_accumulated_credits_count(client):
    u, h = make_user()
    _subscribe(client, h)
    _use(u.id, 110)  # 10 restantes → nível 10 (pula o de 20: só o mais grave é enviado)
    assert _wallet(client, h)["usage"]["alerts_sent"] == [10]
    assert len(_alerts(u.id)) == 1

    client.post(f"{API}/subscriptions/mock-charge", headers=h)  # renovação: +120 acumulam (130 = 108%)
    w = _wallet(client, h)
    assert w["balance"] == 130 and w["usage"]["level"] is None and w["usage"]["alerts_sent"] == []
    assert w["usage"]["consumed"] == 0 and w["usage"]["remaining_percent"] == 108

    _use(u.id, 106)  # 24 = 20% no novo ciclo → novo alerta permitido
    assert _wallet(client, h)["usage"]["alerts_sent"] == [20]
    assert len(_alerts(u.id)) == 2


def test_addon_purchase_updates_balance_and_rising_then_falling_does_not_repeat(client):
    u, h = make_user()
    _subscribe(client, h)
    _use(u.id, 100)  # 20 → alerta de 20%
    assert _wallet(client, h)["usage"]["level"] == 20
    p = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix"}, headers=h).json()
    client.post(f"{API}/payments/{p['id']}/mock-approve", headers=h)
    w = _wallet(client, h)  # saldo e percentual recalculados na hora
    assert w["balance"] == 120 and w["usage"]["remaining_percent"] == 100 and w["usage"]["level"] is None
    _use(u.id, 100)  # cai de novo para 20% no mesmo ciclo: não repete
    assert _wallet(client, h)["usage"]["level"] == 20
    assert len(_alerts(u.id)) == 1


def test_reserved_credits_during_generation_do_not_trigger_alerts(client):
    u, h = make_user()
    _subscribe(client, h)
    with SessionLocal() as db:
        job = _job(db, u.id, 110)
        credits.reserve(db, user_id=u.id, job_id=job, amount=110, description="cortes")
        db.commit()
    w = _wallet(client, h)
    assert (w["balance"], w["reserved"]) == (10, 110)
    assert w["usage"]["level"] is None and w["usage"]["consumed"] == 0 and _alerts(u.id) == []
    with SessionLocal() as db:  # falha técnica: reembolso integral, nada foi consumido
        credits.refund(db, job_id=job, reason="falha técnica")
        db.commit()
    assert _wallet(client, h)["balance"] == 120 and _alerts(u.id) == []

    with SessionLocal() as db:  # agora confirmado: o consumo real dispara o alerta
        job2 = _job(db, u.id, 110)
        credits.reserve(db, user_id=u.id, job_id=job2, amount=110, description="cortes")
        credits.capture(db, job_id=job2)
        credit_alerts.safe_check(db, u.id)  # mesmo gancho usado ao fim de cada geração
        db.commit()
    assert [t for t, _ in _alerts(u.id)] == ["Atenção! Você está com poucos créditos disponíveis."]
    assert _wallet(client, h)["usage"]["consumed"] == 110


def test_users_without_subscription_get_no_alerts(client):
    u, h = make_user(balance=5)  # saldo baixo, mas sem plano
    w = _wallet(client, h)
    assert w["usage"] is None and _alerts(u.id) == []
    _use(u.id, 5)
    assert _wallet(client, h)["usage"] is None and _alerts(u.id) == []


def test_users_do_not_share_alert_history(client):
    a, ha = make_user()
    b, hb = make_user()
    _subscribe(client, ha)
    _subscribe(client, hb)
    _use(a.id, 120)
    assert _wallet(client, ha)["usage"]["alerts_sent"] == [0]
    wb = _wallet(client, hb)
    assert wb["usage"]["alerts_sent"] == [] and wb["usage"]["level"] is None
    assert len(_alerts(a.id)) == 1 and _alerts(b.id) == []
    notes = client.get(f"{API}/notifications", headers=hb).json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert not any(n.get("kind") == "credits_low" for n in items)


def test_level_math_uses_plan_reference():
    assert credit_alerts.level_for(25, 120) is None
    assert credit_alerts.level_for(24, 120) == 20
    assert credit_alerts.level_for(12, 120) == 10
    assert credit_alerts.level_for(0, 120) == 0
    assert credit_alerts.level_for(500, 120) is None  # acumulado acima de 100%
