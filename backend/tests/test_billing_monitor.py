"""Monitoramento do worker billing: execuções registradas, heartbeats, /health/ready e painel admin."""
from datetime import timedelta

import pytest
import redis
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import BillingRun, utcnow
from app.services import billing_monitor as bm
from app.workers import healthcheck, tasks
from tests.conftest import make_user

API = "/api/v1"
OK_OUT = {"payments": {"checked": 3, "recovered": 0, "updated": 1, "errors": 0},
          "subscriptions": {"checked": 2, "recovered": 0, "orphans_canceled": 0, "charges_applied": 1, "errors": 0}}


class FakeRedis:
    def __init__(self):
        self.store, self.down, self.queue = {}, False, 0

    def _up(self):
        if self.down:
            raise redis.ConnectionError("Error connecting to redis://:s3nh4@redis:6379/0")

    def ping(self):
        self._up()
        return True

    def set(self, k, v, nx=False, ex=None):
        self._up()
        if nx and k in self.store:
            return None
        self.store[k] = v.encode() if isinstance(v, str) else v
        return True

    def get(self, k):
        self._up()
        return self.store.get(k)

    def delete(self, k):
        self._up()
        self.store.pop(k, None)

    def llen(self, k):
        self._up()
        return self.queue

    def scan_iter(self, match="*", count=None):
        self._up()
        prefix = match.rstrip("*")
        return [k.encode() for k in list(self.store) if k.startswith(prefix)]


@pytest.fixture
def fr(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(bm, "_redis", lambda: fake)
    monkeypatch.setattr(redis.Redis, "from_url", staticmethod(lambda *a, **k: fake))  # trava da task
    monkeypatch.setattr(get_settings(), "PAYMENT_PROVIDER", "asaas")
    with SessionLocal() as db:
        db.query(BillingRun).delete()
        db.commit()
    return fake


def _alive(fake, tick_age=60, beat_age=10):
    now = utcnow()
    fake.store[bm.worker_key()] = now.isoformat().encode()
    fake.store[bm.BEAT_KEY] = (now - timedelta(seconds=beat_age)).isoformat().encode()
    fake.store[bm.TICK_KEY] = (now - timedelta(seconds=tick_age)).isoformat().encode()


def _run(monkeypatch, result=None, exc=None):
    calls = []

    def tick(deadline=None):
        calls.append(deadline)
        if exc:
            raise exc
        return result if result is not None else OK_OUT

    monkeypatch.setattr(tasks.maintenance, "payments_reconcile_tick", tick)
    return calls


def _runs():
    with SessionLocal() as db:
        return list(db.scalars(select(BillingRun).order_by(BillingRun.started_at)))


def _ready(client):
    r = client.get(f"{API}/health/ready")
    assert r.status_code == 200 and r.json()["checks"]["database"] == "ok"  # nunca derruba a API
    return r.json()


def test_worker_running_normally_is_healthy(client, fr, monkeypatch):
    _alive(fr)
    _run(monkeypatch)
    assert tasks.payments_reconcile_task.run() == OK_OUT
    [run] = _runs()
    assert run.status == "success" and run.processed == 5 and run.errors == 0 and run.duration_ms is not None
    assert run.finished_at and run.reason is None
    c = bm.check()
    assert c["status"] == "ok" and c["problems"] == [] and c["worker"]["status"] == "ok" and c["redis"] == "ok"
    assert c["queue"]["status"] == "ok" and c["seconds_since_success"] is not None
    assert _ready(client) == {"status": "ok", "checks": {"database": "ok", "billing": "ok"},
                              "billing": {"status": "ok", "problems": []}}
    assert healthcheck.main("beat") == 0


def test_worker_stopped_is_degraded_but_api_stays_up(client, fr, monkeypatch):
    _alive(fr)
    _run(monkeypatch)
    tasks.payments_reconcile_task.run()
    bm.stop_heartbeat(bm.worker_key())  # encerramento do worker billing apaga o heartbeat
    body = _ready(client)
    assert body["status"] == "degraded" and body["billing"]["problems"] == ["worker_down"]
    assert bm.check()["worker"] == {"status": "down", "hosts": []}


def test_redis_unavailable_is_reported_without_leaking_url(client, fr):
    fr.down = True
    c = bm.check()
    assert c["redis"] == "error" and "redis_unavailable" in c["problems"] and "s3nh4" not in c["redis_error"]
    body = _ready(client)
    assert body["status"] == "degraded" and "redis_unavailable" in body["billing"]["problems"]
    assert healthcheck.main("beat") == 1
    assert bm.beat("x") is False  # heartbeat sem Redis não levanta exceção


def test_beat_stopped_is_detected(client, fr, monkeypatch):
    _alive(fr, beat_age=bm.HEARTBEAT_TTL + 60, tick_age=bm.TICK_STALE.total_seconds() + 60)
    _run(monkeypatch)
    tasks.payments_reconcile_task.run()
    c = bm.check()
    assert c["beat"]["status"] == "down" and c["problems"] == ["beat_down"] and c["worker"]["status"] == "ok"
    assert healthcheck.main("beat") == 1
    # beat vivo, worker vivo, mas o tique agendado não passa pela fila: fila parada
    _alive(fr, tick_age=bm.TICK_STALE.total_seconds() + 60)
    assert bm.check()["problems"] == ["queue_stalled"]
    fr.queue = bm.QUEUE_BACKLOG_ALERT + 1
    assert "queue_backlog" in bm.check()["problems"]


def test_no_successful_run_for_more_than_two_hours(client, fr, monkeypatch):
    _alive(fr)
    assert "reconcile_stale" in bm.check()["problems"]  # nunca executou: não há falso sucesso
    _run(monkeypatch)
    tasks.payments_reconcile_task.run()
    with SessionLocal() as db:
        run = db.scalar(select(BillingRun))
        run.started_at = run.finished_at = utcnow() - timedelta(hours=2, minutes=5)
        db.commit()
    c = bm.check()
    assert c["status"] == "degraded" and c["problems"] == ["reconcile_stale"] and c["seconds_since_success"] > 7200
    assert _ready(client)["billing"]["problems"] == ["reconcile_stale"]


def test_interrupted_run_is_never_success(client, fr, monkeypatch):
    _alive(fr)
    _run(monkeypatch, exc=SoftTimeLimitExceeded())
    with pytest.raises(SoftTimeLimitExceeded):
        tasks.payments_reconcile_task.run()
    [run] = _runs()
    assert run.status == "interrupted" and run.finished_at and run.reason.startswith("Interrompida")
    c = bm.check()
    assert c["last_success"] is None and {"reconcile_stale", "last_run_failed"} <= set(c["problems"])
    assert tasks.RECONCILE_LOCK not in fr.store  # trava liberada mesmo interrompida
    # worker morto no meio (SIGKILL): a linha fica "running"; depois do limite aparece como travada
    with SessionLocal() as db:
        db.add(BillingRun(id="killed", task=bm.TASK, status="running", started_at=utcnow() - bm.RUN_TIMEOUT - timedelta(minutes=1),
                          processed=0, errors=0, details={}))
        db.commit()
    assert "run_stuck" in bm.check()["problems"]


def test_partial_error_and_failure_are_recorded_without_secrets(client, fr, monkeypatch):
    _alive(fr)
    _run(monkeypatch)
    tasks.payments_reconcile_task.run()
    ok_id = _runs()[0].id
    partial = {"payments": {"checked": 4, "errors": 1}, "subscriptions": {"checked": 1, "errors": 1}}
    _run(monkeypatch, result=partial)
    tasks.payments_reconcile_task.run()
    run = _runs()[-1]
    assert run.status == "partial" and run.processed == 5 and run.errors == 2
    c = bm.check()
    assert "last_run_partial" in c["problems"] and c["last_success"]["id"] == ok_id
    _run(monkeypatch, result={"payments": {"checked": 2, "errors": 0, "stopped": True}})
    tasks.payments_reconcile_task.run()
    assert _runs()[-1].status == "partial" and "Tempo" in _runs()[-1].reason
    _run(monkeypatch, exc=RuntimeError("falha ao chamar https://api?access_token=$aact_hmlg_SEGREDO123 token=abc"))
    with pytest.raises(RuntimeError):
        tasks.payments_reconcile_task.run()
    run = _runs()[-1]
    assert run.status == "failed" and "SEGREDO" not in run.reason and "abc" not in run.reason and "RuntimeError" in run.reason
    assert "last_run_failed" in bm.check()["problems"]


def test_recovery_after_worker_restart(client, fr, monkeypatch):
    with SessionLocal() as db:  # rodada órfã de um worker que caiu
        db.add(BillingRun(id="old", task=bm.TASK, status="running", started_at=utcnow() - bm.RUN_TIMEOUT - timedelta(minutes=5),
                          processed=0, errors=0, details={}))
        db.commit()
    _alive(fr)
    fr.store.pop(bm.worker_key())
    assert {"worker_down", "run_stuck", "reconcile_stale"} <= set(bm.check()["problems"])
    bm.beat(bm.worker_key())  # worker reiniciado volta a gravar o heartbeat
    _run(monkeypatch)
    tasks.payments_reconcile_task.run()
    runs = {r.id: r for r in _runs()}
    assert runs["old"].status == "interrupted" and runs["old"].finished_at  # nunca vira sucesso
    assert bm.check()["status"] == "ok"
    # a mesma task reentregue (acks_late) reaproveita a linha, sem duplicar
    bm.run_started("same")
    bm.run_started("same")
    with SessionLocal() as db:
        assert db.query(BillingRun).filter_by(id="same").count() == 1
        assert db.get(BillingRun, "same").details["redelivered"] == 1


def test_common_user_cannot_access_monitoring(client, fr):
    _, h = make_user()
    assert client.get(f"{API}/admin/monitoring/billing", headers=h).status_code == 403
    assert client.get(f"{API}/admin/monitoring/billing").status_code == 401
    body = _ready(client)  # resposta pública: só códigos, sem hosts, motivos ou contagens
    assert set(body["billing"]) == {"status", "problems"}


def test_admin_sees_monitoring_panel(client, fr, monkeypatch):
    _alive(fr)
    _run(monkeypatch)
    tasks.payments_reconcile_task.run()
    _, h = make_user(role="admin")
    r = client.get(f"{API}/admin/monitoring/billing", headers=h)
    assert r.status_code == 200
    m = r.json()
    assert m["status"] == "ok", m.get("monitor_error")
    assert m["redis"] == "ok" and m["worker"]["status"] == "ok" and m["beat"]["status"] == "ok"
    assert m["last_run"]["status"] == "success" and m["last_run"]["processed"] == 5 and m["last_run"]["errors"] == 0
    assert m["last_run"]["duration_ms"] is not None and m["seconds_since_success"] is not None and len(m["runs"]) == 1
    assert m["stale_after_seconds"] == 7200


def test_monitoring_failure_never_interrupts_reconciliation(client, fr, monkeypatch):
    _alive(fr)
    calls = _run(monkeypatch)

    def broken():
        raise RuntimeError("banco do monitoramento indisponível")

    monkeypatch.setattr(bm, "SessionLocal", broken)
    assert tasks.payments_reconcile_task.run() == OK_OUT and calls  # a rodada roda e devolve o resultado
    assert tasks.RECONCILE_LOCK not in fr.store
    c = bm.check()  # verificar também não levanta: fica degradado, nunca "ok" falso
    assert c["status"] == "degraded" and "monitor_error" in c["problems"]


def test_mock_provider_does_not_require_reconciliation(client, fr, monkeypatch):
    monkeypatch.setattr(get_settings(), "PAYMENT_PROVIDER", "mock")
    assert _ready(client) == {"status": "ok", "checks": {"database": "ok", "billing": "not_required"},
                              "billing": {"status": "not_required", "problems": []}}


def test_only_billing_workers_send_worker_heartbeat():
    assert bm.consumes_billing(["celery", "-A", "x", "worker", "-Q", "billing", "--concurrency", "1"])
    assert bm.consumes_billing(["celery", "worker", "--queues=default,billing"])
    assert bm.consumes_billing(["celery", "worker", "-Qbilling"])
    assert not bm.consumes_billing(["celery", "-A", "x", "worker", "-Q", "default"])
    assert not bm.consumes_billing(["celery", "-A", "x", "beat"])
