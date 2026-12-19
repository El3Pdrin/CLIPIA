"""Fase 11 — integração do Estúdio YouTube com Criar Clipes, Criar Vídeo 3D, Comunidade, Biblioteca,
Créditos, Notificações e Dashboard."""
import os
import tempfile
import uuid

from app.core.db import SessionLocal
from app.models import CreditWallet, VideoAsset, VideoProject, YoutubeChannel, YoutubePublication
from app.providers import registry
from app.providers.base import ProviderResult
from app.providers.media_ai import NoAnimation
from app.providers.registry import get_storage
from app.services import notifications as notif
from app.services import pricing
from tests.conftest import make_user

API = "/api/v1"
P = f"{API}/youtube/productions"


def _balance(uid):
    with SessionLocal() as db:
        return db.query(CreditWallet).filter_by(user_id=uid).one().balance


def _put(key, data, ctype):
    tmp = tempfile.mktemp()
    with open(tmp, "wb") as fh:
        fh.write(data)
    get_storage().put_file(tmp, key, ctype)
    os.remove(tmp)


def _production_with_render(client, balance=0, render=True):
    user, h = make_user(balance=balance)
    with SessionLocal() as db:
        ch = YoutubeChannel(user_id=user.id, youtube_channel_id=f"UC{uuid.uuid4().hex[:10]}", title="Curiosidades do Universo")
        db.add(ch)
        db.commit()
        cid = str(ch.id)
    r = client.post(P, json={"theme": "Os mistérios de Saturno", "mode": "custom", "duration_seconds": 60, "channel_id": cid}, headers=h)
    assert r.status_code == 201, r.text
    pid = uuid.UUID(r.json()["id"])
    ids = {}
    with SessionLocal() as db:
        if render:
            key = f"users/{user.id}/projects/{pid}/renders/test.mp4"
            _put(key, b"\x00\x00\x00\x18ftypmp42" + b"0" * 2000, "video/mp4")
            ra = VideoAsset(user_id=user.id, project_id=pid, kind="render", storage_key=key, content_type="video/mp4",
                            size_bytes=2012, duration_seconds=600, width=1920, height=1080)
            tkey = f"users/{user.id}/projects/{pid}/thumbnails/t.jpg"
            _put(tkey, b"jpegdata", "image/jpeg")
            th = VideoAsset(user_id=user.id, project_id=pid, kind="thumbnail", storage_key=tkey, content_type="image/jpeg", size_bytes=8)
            db.add_all([ra, th])
            db.flush()
            proj = db.get(VideoProject, pid)
            proj.settings = {**proj.settings, "thumbnail_asset_id": str(th.id)}
            proj.status = "completed"
            ids = {"render": str(ra.id), "thumb": str(th.id), "key": key}
        else:
            db.add(VideoAsset(user_id=user.id, project_id=pid, kind="manifest", storage_key=f"users/{user.id}/m.json",
                              content_type="application/json", is_mock=True))
        db.commit()
    return user, h, str(pid), ids


def test_clips_and_community_from_youtube_render(client):
    user, h, pid, ids = _production_with_render(client)
    d = client.get(f"{P}/{pid}", headers=h).json()
    assert d["integrations"] == {"clips_project_id": None, "community_post_id": None, "publishable": True}

    # Criar Clipes: reaproveita o arquivo final, sem novo upload e sem cobrança
    r = client.post(f"{P}/{pid}/clips", headers=h)
    assert r.status_code == 201, r.text
    cid = r.json()["project_id"]
    assert client.post(f"{P}/{pid}/clips", headers=h).json()["project_id"] == cid  # idempotente: não duplica
    assert _balance(user.id) == 0
    cp = client.get(f"{API}/projects/{cid}", headers=h).json()
    assert cp["type"] == "clips" and cp["status"] == "uploaded" and cp["settings"]["origin"]["project_id"] == pid
    with SessionLocal() as db:
        src = db.query(VideoAsset).filter_by(project_id=uuid.UUID(cid), kind="source").one()
        assert src.storage_key == ids["key"] and src.duration_seconds == 600
    q = client.post(f"{API}/clips/projects/{cid}/quote", json={}, headers=h)
    assert q.status_code == 200 and q.json()["credits"] == sum(i["credits"] for i in q.json()["breakdown"]) > pricing.clips_cost(600)
    assert client.get(f"{P}/{pid}", headers=h).json()["integrations"]["clips_project_id"] == cid
    _, hb = make_user()
    assert client.post(f"{P}/{pid}/clips", headers=hb).status_code == 404

    # Comunidade: publicação opcional, explícita e independente do YouTube
    body = {"project_id": pid, "asset_id": ids["render"], "title": "Os mistérios de Saturno", "description": "Vídeo do estúdio",
            "category": "youtube", "thumbnail_asset_id": ids["thumb"], "visibility": "public"}
    assert client.post(f"{API}/community/posts", json={**body, "thumbnail_asset_id": None, "asset_id": str(uuid.uuid4())},
                       headers=h).status_code == 404
    r = client.post(f"{API}/community/posts", json=body, headers=h)
    assert r.status_code == 201, r.text
    post = r.json()
    assert post["kind"] == "youtube"
    feed = client.get(f"{API}/community/feed", params={"filter": "youtube"}, headers=h).json()
    assert [i["id"] for i in feed["items"]] == [post["id"]]
    assert client.get(f"{API}/community/feed", params={"filter": "clips"}, headers=h).json()["items"] == []
    assert client.get(f"{P}/{pid}", headers=h).json()["integrations"]["community_post_id"] == post["id"]
    with SessionLocal() as db:  # publicar na Comunidade não cria publicação no YouTube
        assert db.query(YoutubePublication).filter_by(project_id=uuid.UUID(pid)).count() == 0
    assert client.post(f"{API}/community/posts", json=body, headers=h).status_code == 409

    # sem vídeo final (manifesto de demonstração) não há clipes nem Comunidade
    _, h2, pid2, _ = _production_with_render(client, render=False)
    assert client.get(f"{P}/{pid2}", headers=h2).json()["integrations"]["publishable"] is False
    r = client.post(f"{P}/{pid2}/clips", headers=h2)
    assert r.status_code == 400 and r.json()["code"] == "no_render"


def test_library_projects_and_dashboard(client):
    user, h, pid, ids = _production_with_render(client)
    items = client.get(f"{API}/projects", params={"type": "youtube"}, headers=h).json()["items"]
    assert len(items) == 1
    it = items[0]
    assert it["channel"] == "Curiosidades do Universo" and it["thumbnail_url"] and it["duration_seconds"] == 600
    assert it["credits_used"] == 0 and it["files"] == 2 and it["youtube_status"] is None and it["community_published"] is False
    assert client.get(f"{API}/projects", params={"youtube": "unpublished"}, headers=h).json()["total"] == 1
    assert client.get(f"{API}/projects", params={"youtube": "scheduled"}, headers=h).json()["total"] == 0
    with SessionLocal() as db:
        db.add(YoutubePublication(user_id=user.id, project_id=uuid.UUID(pid), status="scheduled", title="T"))
        db.commit()
    assert client.get(f"{API}/projects", params={"youtube": "scheduled"}, headers=h).json()["total"] == 1
    assert client.get(f"{API}/projects", params={"youtube": "unpublished"}, headers=h).json()["total"] == 0
    assert client.get(f"{API}/projects", params={"has_script": True}, headers=h).json()["total"] == 0
    assert client.get(f"{API}/projects", params={"youtube": "x"}, headers=h).status_code == 422

    thumbs = client.get(f"{API}/library/assets", params={"category": "thumbnails"}, headers=h).json()
    assert thumbs["total"] == 1 and thumbs["items"][0]["project"]["id"] == pid and thumbs["items"][0]["url"]
    vids = client.get(f"{API}/library/assets", params={"category": "youtube_videos"}, headers=h).json()
    assert [i["id"] for i in vids["items"]] == [ids["render"]]
    assert client.get(f"{API}/library/assets", params={"category": "clips"}, headers=h).json()["total"] == 0
    assert client.get(f"{API}/library/assets", params={"category": "outra"}, headers=h).status_code == 422
    _, hb = make_user()  # isolamento entre usuários
    assert client.get(f"{API}/library/assets", params={"category": "thumbnails"}, headers=hb).json()["total"] == 0
    assert client.get(f"{API}/projects", headers=hb).json()["total"] == 0

    s = client.get(f"{API}/users/me/stats", headers=h).json()
    assert s["youtube_projects"] == 1 and s["youtube_scheduled"] == 1 and s["youtube_published"] == 0
    assert s["youtube_videos_completed"] == 0  # sem job de produção concluído: nada é inventado
    assert "youtube" in client.get(f"{API}/credits/pricing", headers=h).json()

    # notificações do estúdio ficam na categoria de projetos (o usuário pode desativá-las)
    assert notif.category_of("youtube_batch") == "projects" and notif.category_of("youtube_publication") == "projects"


class FakeAnimation:
    name, is_mock, label = "fake-3d", True, "Animação 3D"

    def __init__(self):
        self.calls = []

    def configured(self):
        return True

    def animate(self, *, image_path, duration_seconds, aspect, out_path, **kw):
        self.calls.append((duration_seconds, aspect))
        with open(out_path, "wb") as fh:
            fh.write(b"\x00\x00\x00\x18ftypmp42anim")
        return ProviderResult(provider=self.name, is_mock=True)


def test_video_scene_uses_3d_animation_adapter(client, monkeypatch):
    user, h = make_user(balance=2000)
    pid = client.post(P, json={"theme": "Cidade futurista", "mode": "custom", "duration_seconds": 60}, headers=h).json()["id"]
    assert client.post(f"{P}/{pid}/script", headers={**h, "Idempotency-Key": "s1"}).json()["status"] == "succeeded"
    sc = client.get(f"{P}/{pid}", headers=h).json()["scenes"][0]
    assert client.patch(f"{P}/{pid}/scenes/{sc['id']}", json={"media_type": "video"}, headers=h).status_code == 200

    # sem provedor de animação configurado: bloqueia antes de cobrar
    monkeypatch.setattr(registry, "get_animation", lambda: NoAnimation())
    before = _balance(user.id)
    r = client.post(f"{P}/{pid}/produce", headers={**h, "Idempotency-Key": "p0"})
    assert r.status_code == 503, r.text
    assert _balance(user.id) == before

    fake = FakeAnimation()
    monkeypatch.setattr(registry, "get_animation", lambda: fake)
    r = client.post(f"{P}/{pid}/produce", headers={**h, "Idempotency-Key": "p1"})
    assert r.status_code == 200 and r.json()["status"] == "succeeded", r.text
    assert len(fake.calls) == 1  # só a cena marcada como animação usa o módulo 3D
    d = client.get(f"{P}/{pid}", headers=h).json()
    assert d["scenes"][0]["video_url"] and all(s["video_url"] is None for s in d["scenes"][1:])
    with SessionLocal() as db:
        a = db.query(VideoAsset).filter_by(project_id=uuid.UUID(pid), kind="scene_video").one()
        assert a.meta["source"] == "video_3d" and a.scene_id == uuid.UUID(sc["id"])


def test_insufficient_credits_reports_cost_and_balance_and_failure_panel(client, monkeypatch):
    from app.core.errors import TechnicalError

    user, h = make_user(balance=0)
    pid = client.post(P, json={"theme": "Saturno", "mode": "custom", "duration_seconds": 60}, headers=h).json()["id"]
    r = client.post(f"{P}/{pid}/script", headers={**h, "Idempotency-Key": "s0"})
    assert r.status_code == 402
    body = r.json()
    assert body["code"] == "insufficient_credits" and body["balance"] == 0 and body["required"] > 0

    # falha técnica: estorno integral e painel de recuperação com a mensagem
    with SessionLocal() as db:
        from app.services import credits
        credits.add_credits(db, user_id=user.id, amount=500, key=f"t:{user.id}", type_="admin_adjust", description="t")
        db.commit()

    def boom(*a, **k):
        raise TechnicalError("Provedor de roteiro indisponível", code="llm_down")
    monkeypatch.setattr(type(registry.get_llm()), "generate_youtube_script", boom)
    before = _balance(user.id)
    job = client.post(f"{P}/{pid}/script", headers={**h, "Idempotency-Key": "s1"}).json()
    assert job["status"] == "failed" and job["refund_status"] == "refunded"
    assert _balance(user.id) == before
    f = client.get(f"{P}/{pid}", headers=h).json()["last_failure"]
    assert f["type"] == "yt_script" and f["refund_status"] == "refunded" and f["message"]
    monkeypatch.undo()
    assert client.post(f"{P}/{pid}/script", headers={**h, "Idempotency-Key": "s2"}).json()["status"] == "succeeded"
    assert client.get(f"{P}/{pid}", headers=h).json()["last_failure"] is None


def test_concurrent_step_is_blocked_without_double_charge(client):
    from app.models import GenerationJob

    user, h = make_user(balance=500)
    pid = client.post(P, json={"theme": "Marte", "mode": "custom", "duration_seconds": 60}, headers=h).json()["id"]
    with SessionLocal() as db:  # simula uma etapa ainda na fila (ex.: clique duplo em outra aba)
        db.add(GenerationJob(user_id=user.id, project_id=uuid.UUID(pid), type="yt_script", status="queued", cost_credits=0,
                              idempotency_key=f"x:{uuid.uuid4()}"))
        db.commit()
    before = _balance(user.id)
    r = client.post(f"{P}/{pid}/script", headers={**h, "Idempotency-Key": "outra-chave"})
    assert r.status_code == 409, r.text
    assert _balance(user.id) == before
