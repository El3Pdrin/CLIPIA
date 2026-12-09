import uuid

from app.core.db import SessionLocal
from app.core.errors import ProviderError
from app.models import CreditWallet, VideoProject, YoutubeBatchItem
from app.providers import registry
from app.services import youtube_production as prod
from tests.conftest import make_user

B = "/api/v1/youtube/batches"


def _balance(uid):
    with SessionLocal() as db:
        return db.query(CreditWallet).filter_by(user_id=uid).one().balance


def _cost(seconds=60):
    return prod.estimate_seconds(seconds)[0]


def _new(client, h, themes=None, text="", **cfg):
    body = {"name": "Curiosidades do Universo", "themes": themes or [], "import_text": text,
            "config": {"duration_seconds": 60, **cfg}}
    r = client.post(B, json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_import_quote_and_balance_rules(client):
    cost = _cost()
    user, h = make_user(balance=cost * 2)
    parsed = client.post(f"{B}/parse", json={"import_text": "1. Os mistérios de Saturno\n2) Buraco negro por dentro\n- Marte\n\nok"}, headers=h).json()
    assert parsed["items"] == ["Os mistérios de Saturno", "Buraco negro por dentro", "Marte"]
    b = _new(client, h, themes=["Como seria viver em Júpiter?"], text="1. Os mistérios de Saturno\n2. A estrela mais perigosa")
    assert b["total"] == 3 and b["status"] == "draft"
    q = b["quote"]
    assert q["per_video"] == cost and q["total"] == cost * 3 and not q["sufficient"] and q["affordable"] == 2

    # sem saldo para todos e sem escolher execução parcial: não inicia nem cobra nada
    r = client.post(f"{B}/{b['id']}/start", json={"strategy": "all"}, headers=h)
    assert r.status_code == 402 and _balance(user.id) == cost * 2
    with SessionLocal() as db:
        assert db.query(VideoProject).filter_by(user_id=user.id).count() == 0

    # execução parcial escolhida explicitamente: produz enquanto houver saldo
    r = client.post(f"{B}/{b['id']}/start", json={"strategy": "partial"}, headers=h)
    assert r.status_code == 200, r.text
    d = client.get(f"{B}/{b['id']}", headers=h).json()
    assert [i["status"] for i in d["items"]] == ["completed", "completed", "insufficient_balance"]
    assert d["status"] == "completed" and d["overall_progress"] == 100
    assert _balance(user.id) == 0
    assert all(i["project"]["status"] == "completed" for i in d["items"][:2])
    with SessionLocal() as db:
        p = db.get(VideoProject, uuid.UUID(d["items"][0]["project"]["id"]))
        assert p.settings["mode"] == "automatic" and p.settings["batch_id"] == b["id"] and p.settings["metadata"]


def test_one_failure_does_not_stop_others_and_retry(client, monkeypatch):
    cost = _cost()
    user, h = make_user(balance=cost * 5)
    llm_cls = type(registry.get_llm())
    original = llm_cls.generate_youtube_script

    def flaky(self, *, theme, **kw):
        if "FALHA" in theme:
            raise ProviderError("provedor indisponível", provider="mock")
        return original(self, theme=theme, **kw)

    monkeypatch.setattr(llm_cls, "generate_youtube_script", flaky)
    b = _new(client, h, themes=["Os anéis de Saturno", "Tema FALHA proposital", "O lado desconhecido de Marte"])
    client.post(f"{B}/{b['id']}/start", json={"strategy": "all"}, headers=h)
    d = client.get(f"{B}/{b['id']}", headers=h).json()
    assert [i["status"] for i in d["items"]] == ["completed", "failed", "completed"]
    assert "devolvidos" in d["items"][1]["error_message"]
    assert _balance(user.id) == cost * 3  # a falha técnica foi estornada integralmente

    monkeypatch.setattr(llm_cls, "generate_youtube_script", original)
    failed_project = d["items"][1]["project"]["id"]
    r = client.post(f"{B}/{b['id']}/retry", json={}, headers=h).json()
    assert r["status"] == "paused" and r["items"][1]["status"] == "pending" and r["items"][1]["project"] is None
    client.post(f"{B}/{b['id']}/start", json={"strategy": "all"}, headers=h)
    d = client.get(f"{B}/{b['id']}", headers=h).json()
    assert [i["status"] for i in d["items"]] == ["completed"] * 3 and d["items"][1]["attempts"] == 2
    with SessionLocal() as db:
        assert db.get(VideoProject, uuid.UUID(failed_project)).deleted_at is not None


def test_pause_reorder_cancel_and_isolation(client, monkeypatch):
    user, h = make_user(balance=_cost() * 10)
    _, h2 = make_user()
    b = _new(client, h, themes=["Primeiro tema", "Segundo tema", "Terceiro tema"])
    assert client.get(f"{B}/{b['id']}", headers=h2).status_code == 404
    assert client.post(f"{B}/{b['id']}/start", json={"strategy": "all"}, headers=h2).status_code == 404

    ids = [i["id"] for i in b["items"]]
    r = client.put(f"{B}/{b['id']}/order", json={"ids": [ids[2], ids[0], ids[1]]}, headers=h).json()
    assert [i["theme"] for i in r["items"]] == ["Terceiro tema", "Primeiro tema", "Segundo tema"]
    assert client.put(f"{B}/{b['id']}/order", json={"ids": ids[:2]}, headers=h).status_code == 422

    # pausa logo após o primeiro vídeo: os demais ficam pendentes
    from app.services import youtube_batch

    real_start = youtube_batch._start_item

    def start_then_pause(db, batch, item):
        job = real_start(db, batch, item)
        batch = db.get(type(batch), batch.id)
        batch.status = "paused"
        db.commit()
        return job

    monkeypatch.setattr(youtube_batch, "_start_item", start_then_pause)
    client.post(f"{B}/{b['id']}/start", json={"strategy": "all"}, headers=h)
    monkeypatch.setattr(youtube_batch, "_start_item", real_start)
    d = client.get(f"{B}/{b['id']}", headers=h).json()
    assert d["status"] == "paused" and [i["status"] for i in d["items"]] == ["completed", "pending", "pending"]

    r = client.post(f"{B}/{b['id']}/items", json={"themes": ["Quarto tema"]}, headers=h).json()
    assert r["total"] == 4
    assert client.patch(f"{B}/{b['id']}", json={"config": {"duration_seconds": 120}}, headers=h).status_code == 200
    r = client.post(f"{B}/{b['id']}/cancel", headers=h).json()
    assert r["status"] == "cancelled" and [i["status"] for i in r["items"]] == ["completed", "cancelled", "cancelled", "cancelled"]
    with SessionLocal() as db:
        assert db.query(YoutubeBatchItem).filter_by(status="running").count() == 0
    assert client.delete(f"{B}/{b['id']}", headers=h).status_code == 204
    with SessionLocal() as db:  # a produção concluída continua em Meus Projetos
        assert db.query(VideoProject).filter(VideoProject.user_id == user.id, VideoProject.deleted_at.is_(None)).count() == 1


def test_item_is_claimed_once_and_lost_job_link_is_recovered(client, monkeypatch):
    from app.models import GenerationJob, YoutubeBatchJob
    from app.services import jobs, youtube_batch as yb
    cost = _cost()
    u, h = make_user(balance=cost * 3)
    b = _new(client, h, themes=["Os mistérios de Saturno"])
    monkeypatch.setattr(jobs, "enqueue", lambda jid: None)
    with SessionLocal() as other:  # outra chamada que já tinha lido o item como pendente
        ob = other.get(YoutubeBatchJob, uuid.UUID(b["id"]))
        oit = yb.items_of(other, ob)[0]
        assert oit.status == "pending"
        other.expunge_all()
        other.rollback()
        assert client.post(f"{B}/{b['id']}/start", json={"strategy": "all"}, headers=h).status_code == 200
        assert yb._start_item(other, other.get(YoutubeBatchJob, ob.id), oit) is None
    with SessionLocal() as db:
        assert db.query(GenerationJob).filter_by(user_id=u.id).count() == 1
        it = db.query(YoutubeBatchItem).filter_by(batch_id=uuid.UUID(b["id"])).one()
        jid, it.job_id = it.job_id, None
        db.commit()
        yb.advance(db, uuid.UUID(b["id"]))
        db.refresh(it)
        assert it.job_id == jid and it.status == "running"
        assert db.query(GenerationJob).filter_by(user_id=u.id).count() == 1
    assert _balance(u.id) == cost * 2
