import threading
import uuid

import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.errors import InsufficientCredits
from app.models import CreditReservation, CreditTransaction, CreditWallet, GenerationJob
from app.services import credits
from tests.conftest import make_user


def _wallet_api(client, h):
    w = client.get(f"/api/v1/credits/wallet", headers=h).json()
    return {"balance": w["balance"], "reserved": w["reserved"]}


API = "/api/v1"


def _job(user_id, cost=30) -> uuid.UUID:
    s = SessionLocal()
    j = GenerationJob(user_id=user_id, type="story_generate", cost_credits=cost, idempotency_key=str(uuid.uuid4()), params={}, logs=[])
    s.add(j)
    s.commit()
    jid = j.id
    s.close()
    return jid


def _wallet(user_id) -> CreditWallet:
    s = SessionLocal()
    w = s.scalar(select(CreditWallet).where(CreditWallet.user_id == user_id))
    s.close()
    return w


def test_concurrent_reservations_of_same_balance():
    u, _ = make_user(balance=30)
    jobs = [_job(u.id) for _ in range(8)]
    results, barrier = [], threading.Barrier(len(jobs))

    def worker(jid):
        s = SessionLocal()
        barrier.wait()
        try:
            credits.reserve(s, user_id=u.id, job_id=jid, amount=30, description="t")
            s.commit()
            results.append("ok")
        except InsufficientCredits:
            s.rollback()
            results.append("no")
        finally:
            s.close()

    ts = [threading.Thread(target=worker, args=(j,)) for j in jobs]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert results.count("ok") == 1 and results.count("no") == 7
    w = _wallet(u.id)
    assert (w.balance, w.reserved) == (0, 30)


def test_reserve_capture_refund_idempotent():
    u, _ = make_user(balance=50)
    jid = _job(u.id)
    s = SessionLocal()
    r1 = credits.reserve(s, user_id=u.id, job_id=jid, amount=30, description="t")
    r2 = credits.reserve(s, user_id=u.id, job_id=jid, amount=30, description="t")  # mesma reserva
    s.commit()
    assert r1.id == r2.id
    assert credits.capture(s, job_id=jid) is True
    assert credits.capture(s, job_id=jid) is False  # nunca dois débitos
    s.commit()
    assert (_wallet(u.id).balance, _wallet(u.id).reserved) == (20, 0)
    assert credits.refund(s, job_id=jid, reason="falha") is True
    assert credits.refund(s, job_id=jid, reason="falha") is False  # nunca dois reembolsos
    s.commit()
    assert _wallet(u.id).balance == 50
    types = [t.type for t in s.scalars(select(CreditTransaction).where(CreditTransaction.job_id == jid))]
    assert sorted(types) == ["capture", "refund", "reserve"]
    s.close()


def test_concurrent_duplicate_refunds():
    u, _ = make_user(balance=30)
    jid = _job(u.id)
    s = SessionLocal()
    credits.reserve(s, user_id=u.id, job_id=jid, amount=30, description="t")
    s.commit()
    s.close()
    out, barrier = [], threading.Barrier(5)

    def worker():
        s2 = SessionLocal()
        barrier.wait()
        out.append(credits.refund(s2, job_id=jid, reason="x"))
        s2.commit()
        s2.close()

    ts = [threading.Thread(target=worker) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert out.count(True) == 1
    w = _wallet(u.id)
    assert (w.balance, w.reserved) == (30, 0)


def test_insufficient_balance_never_negative():
    u, _ = make_user(balance=10)
    s = SessionLocal()
    with pytest.raises(InsufficientCredits):
        credits.reserve(s, user_id=u.id, job_id=_job(u.id), amount=30, description="t")
    s.rollback()
    with pytest.raises(InsufficientCredits):
        credits.debit_credits(s, user_id=u.id, amount=11, key="k1", type_="admin_adjust", description="x")
    s.rollback()
    assert _wallet(u.id).balance == 10
    assert s.scalar(select(CreditReservation)) is None
    s.close()


def test_ledger_is_immutable():
    u, _ = make_user(balance=10)
    s = SessionLocal()
    tx = s.scalar(select(CreditTransaction).where(CreditTransaction.user_id == u.id))
    tx.amount = 999
    with pytest.raises(RuntimeError):
        s.flush()
    s.rollback()
    with pytest.raises(RuntimeError):
        s.delete(s.scalar(select(CreditTransaction)))
        s.flush()
    s.close()


def _story_ready(client, h):
    p = client.post(f"{API}/projects", json={"type": "stories", "title": "Nova história"}, headers=h).json()
    r = client.post(f"{API}/stories/projects/{p['id']}/script", json={"prompt": "Um gato astronauta explora Marte", "duration_seconds": 30}, headers=h)
    assert r.status_code == 202 and r.json()["status"] == "succeeded", r.text
    return p["id"]


def test_generation_consumes_and_no_balance_returns_402(client):
    _, h = make_user(balance=20)
    pid = _story_ready(client, h)
    q = client.post(f"{API}/stories/projects/{pid}/quote", headers=h).json()
    assert q["credits"] == 18 and q["sufficient"]
    r = client.post(f"{API}/stories/projects/{pid}/generate", headers={**h, "Idempotency-Key": "gen-1"})
    assert r.status_code == 202 and r.json()["status"] == "succeeded", r.text
    # mesma chave de idempotência: não cobra de novo
    r2 = client.post(f"{API}/stories/projects/{pid}/generate", headers={**h, "Idempotency-Key": "gen-1"})
    assert r2.json()["id"] == r.json()["id"]
    assert _wallet_api(client, h) == {"balance": 2, "reserved": 0}
    r3 = client.post(f"{API}/stories/projects/{pid}/generate", headers={**h, "Idempotency-Key": "gen-2"})
    assert r3.status_code == 402
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == 2
    consumo = client.get(f"{API}/credits/transactions", params={"tool": "video_3d"}, headers=h).json()["items"]
    assert consumo and all(t["tool"] == "video_3d" for t in consumo)
    assert client.get(f"{API}/credits/transactions", params={"tool": "clipes"}, headers=h).json()["total"] == 0


def test_technical_failure_after_reservation_refunds(client, monkeypatch):
    _, h = make_user(balance=30)
    pid = _story_ready(client, h)
    from app.core.errors import ProviderError
    from app.providers import media_ai

    def boom(*a, **k):
        raise ProviderError("imagem indisponível", provider="mock-image")

    monkeypatch.setattr(media_ai.MockImage, "generate_image", boom)
    r = client.post(f"{API}/stories/projects/{pid}/generate", headers=h)
    job = r.json()
    assert job["status"] == "failed" and job["failure_kind"] == "technical" and job["refund_status"] == "refunded"
    assert _wallet_api(client, h) == {"balance": 30, "reserved": 0}
    txs = client.get(f"{API}/credits/transactions", headers=h).json()["items"]
    assert [t["type"] for t in txs][:2] == ["refund", "reserve"]


def test_user_failure_is_not_refunded(client, monkeypatch):
    _, h = make_user(balance=30)
    pid = _story_ready(client, h)
    from app.core.errors import UserInputError
    from app.providers import media_ai

    def refuse(*a, **k):
        raise UserInputError("conteúdo não permitido no prompt")

    monkeypatch.setattr(media_ai.MockImage, "generate_image", refuse)
    job = client.post(f"{API}/stories/projects/{pid}/generate", headers=h).json()
    assert job["failure_kind"] == "user" and job["refund_status"] == "denied"
    assert _wallet_api(client, h) == {"balance": 12, "reserved": 0}
