"""Máquina de estados dos jobs (E4), classificação de erros (E5), tempo máximo e job órfão após queda do worker."""
import uuid
from datetime import timedelta

import pytest
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import Conflict, DomainError, Forbidden, InsufficientCredits, NotFound, UserInputError
from app.models import CreditWallet, GenerationJob, VideoProject, utcnow
from app.services import credits, jobs
from tests.conftest import make_user


def _setup(status="queued", started_ago=None):
    u, _ = make_user(balance=100)
    jid = uuid.uuid4()
    with SessionLocal() as db:
        proj = VideoProject(user_id=u.id, type="stories", title="t", status="processing")
        db.add(proj)
        db.flush()
        db.add(GenerationJob(id=jid, user_id=u.id, project_id=proj.id, type="story_generate", status=status, cost_credits=10,
                             params={}, logs=[], idempotency_key=f"st-{jid.hex}",
                             started_at=utcnow() - started_ago if started_ago else None))
        db.flush()
        credits.reserve(db, user_id=u.id, job_id=jid, amount=10, description="x")
        db.commit()
    return u, jid


def _state(u, jid):
    with SessionLocal() as db:
        j = db.get(GenerationJob, jid)
        bal = db.scalar(select(CreditWallet.balance).where(CreditWallet.user_id == u.id))
        return j, bal


def _use_handler(monkeypatch, fn):
    monkeypatch.setattr(jobs, "_handlers", lambda: {"story_generate": fn})


class FakeRedis:
    def __init__(self):
        self.keys, self.sets = {}, 0

    def set(self, k, v, ex=None):
        self.sets += 1
        self.keys[k] = v

    def exists(self, k):
        return int(k in self.keys)

    def delete(self, k):
        self.keys.pop(k, None)


@pytest.fixture
def worker_mode(monkeypatch):
    """Simula o worker real (fora do modo imediato) com um Redis em memória."""
    r = FakeRedis()
    monkeypatch.setattr(get_settings(), "CELERY_TASK_ALWAYS_EAGER", False)
    monkeypatch.setattr(jobs, "_redis", lambda: r)
    return r


# ---------- E4: corrida reaper x worker
def test_job_failed_by_reaper_while_running_never_becomes_succeeded(monkeypatch):
    u, jid = _setup()
    monkeypatch.setattr(jobs, "enqueue", lambda j: None)
    discarded = []
    orig_discard = jobs.discard_outputs
    monkeypatch.setattr(jobs, "discard_outputs", lambda db, job: (discarded.append(job.id), orig_discard(db, job)))

    def handler(db, job):
        db.commit()
        with SessionLocal() as other:  # reaper roda em paralelo: o job passou do tempo máximo
            other.get(GenerationJob, jid).started_at = utcnow() - timedelta(hours=7)
            other.commit()
        jobs.reap_stale_jobs()
        job.result = {"done": True}  # o handler termina depois, com resultado

    _use_handler(monkeypatch, handler)
    jobs.run_job(str(jid))
    j, bal = _state(u, jid)
    assert j.status == "failed" and j.error_code == "timeout" and j.failure_kind == "technical"
    assert j.refund_status == "refunded" and bal == 100  # reembolso uma vez, sem captura
    assert any(l.get("stage") == "late_result" for l in j.logs)
    assert discarded.count(jid) == 2  # na falha e no resultado tardio


def test_fail_job_does_not_touch_a_finished_job():
    u, jid = _setup()
    with SessionLocal() as db:
        j = db.get(GenerationJob, jid)
        j.status = "succeeded"
        credits.capture(db, job_id=jid)
        db.commit()
    with SessionLocal() as db:
        assert jobs.fail_job(db, db.get(GenerationJob, jid), code="timeout", message="x", technical=True) is False
        db.commit()
    j, bal = _state(u, jid)
    assert j.status == "succeeded" and j.refund_status != "refunded" and bal == 90


def test_success_path_still_captures_once(monkeypatch):
    u, jid = _setup()
    _use_handler(monkeypatch, lambda db, job: None)
    jobs.run_job(str(jid))
    jobs.run_job(str(jid))  # reentrega de um job concluído: nada muda
    j, bal = _state(u, jid)
    assert j.status == "succeeded" and bal == 90


# ---------- E5: erros internos no meio do job são falha técnica (reembolso); entrada do usuário é cobrada
@pytest.mark.parametrize("exc", [
    Conflict("conflito"), NotFound("cena removida"), InsufficientCredits("saldo"), Forbidden("sem acesso"),
    DomainError("YouTube indisponível", "youtube_unavailable"),
])
def test_internal_domain_errors_are_refunded(monkeypatch, exc):
    u, jid = _setup()

    def handler(db, job):
        raise exc

    _use_handler(monkeypatch, handler)
    jobs.run_job(str(jid))
    j, bal = _state(u, jid)
    assert j.status == "failed" and j.failure_kind == "technical" and j.refund_status == "refunded" and bal == 100


def test_user_input_error_is_still_charged(monkeypatch):
    u, jid = _setup()

    def handler(db, job):
        raise UserInputError("roteiro inválido")

    _use_handler(monkeypatch, handler)
    jobs.run_job(str(jid))
    j, bal = _state(u, jid)
    assert j.status == "failed" and j.failure_kind == "user" and bal == 90


def test_soft_time_limit_is_technical_timeout(monkeypatch):
    u, jid = _setup()

    def handler(db, job):
        raise SoftTimeLimitExceeded()

    _use_handler(monkeypatch, handler)
    jobs.run_job(str(jid))
    j, bal = _state(u, jid)
    assert j.status == "failed" and j.error_code == "timeout" and j.refund_status == "refunded" and bal == 100


def test_task_has_time_limits():
    from app.workers.tasks import run_job_task

    assert run_job_task.soft_time_limit == jobs.JOB_SOFT_TIME_LIMIT < run_job_task.time_limit == jobs.JOB_TIME_LIMIT


# ---------- job reentregue / órfão após queda do worker
def test_redelivered_job_with_dead_worker_fails_now_with_refund(worker_mode):
    u, jid = _setup(status="running", started_ago=timedelta(minutes=15))
    jobs.run_job(str(jid))
    j, bal = _state(u, jid)
    assert j.status == "failed" and j.error_code == "worker_lost" and j.refund_status == "refunded" and bal == 100


def test_redelivered_job_with_live_worker_is_untouched(worker_mode):
    u, jid = _setup(status="running", started_ago=timedelta(minutes=15))
    worker_mode.set(jobs._hb_key(jid), "x")
    jobs.run_job(str(jid))
    j, bal = _state(u, jid)
    assert j.status == "running" and bal == 90  # reserva mantida


def test_recently_started_job_without_heartbeat_is_untouched(worker_mode):
    u, jid = _setup(status="running", started_ago=timedelta(minutes=2))
    jobs.run_job(str(jid))
    assert _state(u, jid)[0].status == "running"


def test_redis_down_never_fails_a_running_job(worker_mode, monkeypatch):
    u, jid = _setup(status="running", started_ago=timedelta(minutes=30))

    def boom():
        raise ConnectionError("redis fora")

    monkeypatch.setattr(jobs, "_redis", boom)
    jobs.run_job(str(jid))
    jobs.reap_stale_jobs()
    assert _state(u, jid)[0].status == "running"


def test_reaper_fails_orphan_without_waiting_6h(worker_mode, monkeypatch):
    monkeypatch.setattr(jobs, "enqueue", lambda j: None)
    u, dead = _setup(status="running", started_ago=timedelta(minutes=20))
    _, alive = _setup(status="running", started_ago=timedelta(minutes=20))
    worker_mode.set(jobs._hb_key(alive), "x")
    jobs.reap_stale_jobs()
    j, bal = _state(u, dead)
    assert j.status == "failed" and j.error_code == "worker_lost" and bal == 100
    assert _state(u, alive)[0].status == "running"


def test_worker_writes_and_clears_heartbeat(worker_mode, monkeypatch):
    u, jid = _setup()
    seen = []
    _use_handler(monkeypatch, lambda db, job: seen.append(worker_mode.exists(jobs._hb_key(jid))))
    jobs.run_job(str(jid))
    assert seen == [1] and not worker_mode.exists(jobs._hb_key(jid))
    assert _state(u, jid)[0].status == "succeeded"
