import json
import os
import tempfile
import uuid
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import VideoAsset, VideoProject, YoutubeChannel, YoutubeChannelCredential, YoutubePublication, utcnow
from app.providers.registry import get_storage
from app.services import youtube as yt
from app.services import youtube_publish as pubs
from tests.conftest import make_user
from tests.test_youtube_channels import FakeFernet

API = "/api/v1/youtube"
P = f"{API}/publications"
VIDEO = bytes(range(256)) * 12  # 3072 bytes → 3 partes de 1024


def _r(status, body=None, headers=None):
    return httpx.Response(status, json=body if body is not None else {}, headers=headers or {},
                          request=httpx.Request("PUT", "https://upload.youtube"))


class FakeYouTube:
    def __init__(self):
        self.init_calls, self.puts, self.thumbs, self.received = [], 0, [], bytearray()
        self.fail_after = None  # falha (500) a partir da N-ésima parte

    def init(self, token, metadata, size, content_type, notify):
        self.init_calls.append({"token": token, "metadata": metadata, "size": size, "notify": notify})
        return _r(200, headers={"Location": "https://upload.youtube/session/abc"})

    def put(self, url, token, data, start, total):
        self.puts += 1
        if self.fail_after is not None and len(self.received) >= self.fail_after:
            return _r(500)
        assert start == len(self.received)
        self.received += data
        if len(self.received) >= total:
            return _r(201, {"id": "vid123"})
        return _r(308, headers={"Range": f"bytes=0-{len(self.received) - 1}"})

    def status(self, url, token, total):
        if not self.received:
            return _r(308)
        return _r(308, headers={"Range": f"bytes=0-{len(self.received) - 1}"})

    def thumb(self, token, video_id, data, content_type):
        self.thumbs.append(video_id)
        return _r(200, {"items": []})


@pytest.fixture
def ytfake(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setattr(s, "GOOGLE_CLIENT_SECRET", "secret")
    monkeypatch.setattr(yt, "_fernet", lambda: FakeFernet())
    monkeypatch.setattr(pubs, "CHUNK", 1024)
    monkeypatch.setattr(pubs.time, "sleep", lambda *_: None)
    f = FakeYouTube()
    monkeypatch.setattr(pubs, "_http_init", f.init)
    monkeypatch.setattr(pubs, "_http_put", f.put)
    monkeypatch.setattr(pubs, "_http_status", f.status)
    monkeypatch.setattr(pubs, "_http_thumbnail", f.thumb)
    return f


def _setup(client, *, upload_scope=True, real_video=True, balance=500):
    user, h = make_user(balance=balance)
    with SessionLocal() as db:
        ch = YoutubeChannel(user_id=user.id, youtube_channel_id=f"UC{uuid.uuid4().hex[:10]}", title="Canal Real", status="active",
                            is_default=True)
        db.add(ch)
        db.flush()
        scopes = [yt.SCOPE_READONLY] + ([yt.SCOPE_UPLOAD] if upload_scope else [])
        db.add(YoutubeChannelCredential(channel_id=ch.id, refresh_token_enc=yt.encrypt("refresh"), access_token_enc=yt.encrypt("tok"),
                                        access_token_expires_at=utcnow() + timedelta(hours=1), scopes=scopes))
        db.commit()
        cid = ch.id
    r = client.post(f"{API}/productions", json={"theme": "Os anéis de Saturno", "mode": "custom", "duration_seconds": 60,
                                                 "channel_id": str(cid)}, headers=h)
    assert r.status_code == 201, r.text
    pid = uuid.UUID(r.json()["id"])
    with SessionLocal() as db:
        if real_video:
            tmp = tempfile.mktemp(suffix=".mp4")
            with open(tmp, "wb") as fh:
                fh.write(VIDEO)
            key = f"users/{user.id}/youtube/{pid}/render-test.mp4"
            get_storage().put_file(tmp, key, "video/mp4")
            os.remove(tmp)
            db.add(VideoAsset(user_id=user.id, project_id=pid, kind="render", storage_key=key, content_type="video/mp4",
                              size_bytes=len(VIDEO), duration_seconds=60))
            tkey = f"users/{user.id}/youtube/{pid}/thumb-test.jpg"
            tmp = tempfile.mktemp(suffix=".jpg")
            with open(tmp, "wb") as fh:
                fh.write(b"jpegdata")
            get_storage().put_file(tmp, tkey, "image/jpeg")
            os.remove(tmp)
            th = VideoAsset(user_id=user.id, project_id=pid, kind="thumbnail", storage_key=tkey, content_type="image/jpeg", size_bytes=8)
            db.add(th)
            db.flush()
            proj = db.get(VideoProject, pid)
            proj.settings = {**(proj.settings or {}), "thumbnail_asset_id": str(th.id)}
        else:
            db.add(VideoAsset(user_id=user.id, project_id=pid, kind="manifest", storage_key=f"users/{user.id}/m.json",
                              content_type="application/json", is_mock=True))
        db.commit()
    return user, h, pid, cid


def _ready(client, h, pid, **patch):
    r = client.post(P, json={"project_id": str(pid)}, headers=h)
    assert r.status_code == 201, r.text
    pub = r.json()
    r = client.patch(f"{P}/{pub['id']}", json={"options": {"made_for_kids": False}, "title": "Os anéis de Saturno", **patch}, headers=h)
    assert r.status_code == 200, r.text
    r = client.post(f"{P}/{pub['id']}/review", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "awaiting_approval", r.text
    return r.json()


def test_never_uploads_without_explicit_confirmation(client, ytfake):
    _, h, pid, _ = _setup(client)
    pub = client.post(P, json={"project_id": str(pid)}, headers=h).json()
    assert pub["status"] == "draft" and pub["visibility"] == "private"
    assert client.post(P, json={"project_id": str(pid)}, headers=h).status_code == 409  # já está na fila

    # confirmar sem revisar → recusado
    assert client.post(f"{P}/{pub['id']}/confirm", json={"fingerprint": "0" * 64, "when": "now"}, headers=h).status_code == 409
    # revisão aponta a declaração obrigatória "feito para crianças"
    r = client.post(f"{P}/{pub['id']}/review", headers=h).json()
    assert r["status"] == "in_review" and any(i["code"] == "criancas" for i in r["review"]["issues"])
    client.patch(f"{P}/{pub['id']}", json={"options": {"made_for_kids": False}}, headers=h)
    r = client.post(f"{P}/{pub['id']}/review", headers=h).json()
    assert r["status"] == "awaiting_approval" and r["fingerprint"]
    # fingerprint diferente do que foi exibido → recusado, nada enviado
    bad = client.post(f"{P}/{pub['id']}/confirm", json={"fingerprint": "f" * 64, "when": "now"}, headers=h)
    assert bad.status_code == 409
    assert ytfake.init_calls == [] and ytfake.puts == 0

    ok = client.post(f"{P}/{pub['id']}/confirm", json={"fingerprint": r["fingerprint"], "when": "now"}, headers=h)
    assert ok.status_code == 200, ok.text
    done = client.get(f"{P}/{pub['id']}", headers=h).json()
    assert done["status"] == "published" and done["youtube_video_id"] == "vid123" and done["progress"] == 100
    assert done["youtube_url"].endswith("vid123") and done["thumbnail_status"] == "applied" and ytfake.thumbs == ["vid123"]
    assert bytes(ytfake.received) == VIDEO and ytfake.puts == 3
    meta = ytfake.init_calls[0]["metadata"]
    assert meta["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True,
                              "embeddable": True}
    assert meta["snippet"]["categoryId"] == "27"
    hist = [a["action"] for a in client.get(f"{P}/{pub['id']}/history", headers=h).json()["items"]]
    assert {"created", "confirmed", "upload_started", "uploaded"} <= set(hist)
    # tokens e sessão de upload nunca aparecem na API
    raw = json.dumps(done)
    assert "session/abc" not in raw and "tok" not in raw.replace("tokens", "")
    lst = client.get(P, params={"view": "history"}, headers=h).json()
    assert lst["quota"]["used"] >= get_settings().YOUTUBE_UPLOAD_QUOTA_COST
    assert [i["id"] for i in lst["items"]] == [pub["id"]]


def test_edit_after_confirmation_requires_new_confirmation_and_schedule_runs(client, ytfake):
    _, h, pid, _ = _setup(client)
    when = (utcnow() + timedelta(days=1)).isoformat()
    pub = _ready(client, h, pid, scheduled_at=when)
    # com agendamento, "publicar agora" é recusado
    assert client.post(f"{P}/{pub['id']}/confirm", json={"fingerprint": pub["fingerprint"], "when": "now"}, headers=h).status_code == 422
    r = client.post(f"{P}/{pub['id']}/confirm", json={"fingerprint": pub["fingerprint"], "when": "schedule"}, headers=h).json()
    assert r["status"] == "scheduled" and r["confirmed_at"]

    # editar o título depois de confirmar descarta a confirmação
    r = client.patch(f"{P}/{pub['id']}", json={"title": "Novo título"}, headers=h).json()
    assert r["status"] == "draft" and r["confirmed_at"] is None
    with SessionLocal() as db:
        p = db.get(YoutubePublication, uuid.UUID(pub["id"]))
        p.scheduled_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert pubs.process_due() == 0 and ytfake.init_calls == []  # rascunho vencido nunca é enviado

    with SessionLocal() as db:
        db.get(YoutubePublication, uuid.UUID(pub["id"])).scheduled_at = utcnow() + timedelta(hours=2)
        db.commit()
    r = client.post(f"{P}/{pub['id']}/review", headers=h).json()
    r = client.post(f"{P}/{pub['id']}/confirm", json={"fingerprint": r["fingerprint"], "when": "schedule"}, headers=h).json()
    assert r["status"] == "scheduled"
    # chega a hora: o agendador envia a publicação confirmada
    with SessionLocal() as db:
        p = db.get(YoutubePublication, uuid.UUID(pub["id"]))
        p.scheduled_at = utcnow() - timedelta(minutes=1)
        p.confirmed_fingerprint = pubs.fingerprint(p)  # mesmos dados confirmados, só o relógio avançou
        db.commit()
    assert pubs.process_due() == 1
    done = client.get(f"{P}/{pub['id']}", headers=h).json()
    assert done["status"] == "published" and ytfake.init_calls[0]["metadata"]["snippet"]["title"] == "Novo título"


def test_interrupted_upload_resumes_from_last_byte(client, ytfake):
    _, h, pid, _ = _setup(client)
    pub = _ready(client, h, pid)
    ytfake.fail_after = 1024  # a segunda parte falha repetidamente
    client.post(f"{P}/{pub['id']}/confirm", json={"fingerprint": pub["fingerprint"], "when": "now"}, headers=h)
    r = client.get(f"{P}/{pub['id']}", headers=h).json()
    assert r["status"] == "failed" and r["resumable"] and r["can_retry"] and r["bytes_uploaded"] == 1024
    assert "instável" in r["error_message"]

    ytfake.fail_after = None
    r = client.post(f"{P}/{pub['id']}/retry", headers=h)
    assert r.status_code == 200, r.text
    done = client.get(f"{P}/{pub['id']}", headers=h).json()
    assert done["status"] == "published" and bytes(ytfake.received) == VIDEO
    assert len(ytfake.init_calls) == 1  # retomou a mesma sessão, sem nova cota de envio
    hist = [a["action"] for a in client.get(f"{P}/{pub['id']}/history", headers=h).json()["items"]]
    assert "resumed" in hist and "failed" in hist


def test_blockers_scope_authorization_and_demo_video(client, ytfake):
    _, h, pid, cid = _setup(client, upload_scope=False, real_video=False)
    pub = client.post(P, json={"project_id": str(pid)}, headers=h).json()
    client.patch(f"{P}/{pub['id']}", json={"options": {"made_for_kids": True}}, headers=h)
    r = client.post(f"{P}/{pub['id']}/review", headers=h).json()
    codes = {i["code"] for i in r["review"]["issues"]}
    assert {"escopo_upload", "video_demo"} <= codes and r["status"] == "in_review" and r["fingerprint"] is None
    assert r["channel"]["can_upload"] is False

    a = client.post(f"{P}/authorize-upload", json={"channel_id": str(cid)}, headers=h)
    assert a.status_code == 200
    q = parse_qs(urlparse(a.json()["authorization_url"]).query)
    assert yt.SCOPE_UPLOAD in q["scope"][0].split() and q["include_granted_scopes"] == ["true"]
    assert yt.state_return(q["state"][0]) == "/app/youtube/publicacoes"
    assert "password" not in a.text.lower()


def test_isolation_cancel_delete_and_quota(client, ytfake, monkeypatch):
    _, h, pid, _ = _setup(client)
    _, h2, _, _ = _setup(client)
    pub = _ready(client, h, pid, scheduled_at=(utcnow() + timedelta(days=2)).isoformat())
    assert client.get(f"{P}/{pub['id']}", headers=h2).status_code == 404
    assert client.post(f"{P}/{pub['id']}/cancel", headers=h2).status_code == 404
    assert all(i["id"] != pub["id"] for i in client.get(P, headers=h2).json()["items"])

    client.post(f"{P}/{pub['id']}/confirm", json={"fingerprint": pub["fingerprint"], "when": "schedule"}, headers=h)
    r = client.post(f"{P}/{pub['id']}/cancel", headers=h).json()
    assert r["status"] == "cancelled" and r["confirmed_at"] is None
    assert client.post(f"{P}/{pub['id']}/retry", headers=h).status_code == 409
    assert client.delete(f"{P}/{pub['id']}", headers=h).status_code == 204

    # cota diária esgotada: falha clara, sem chamar a API
    monkeypatch.setattr(get_settings(), "YOUTUBE_UPLOAD_DAILY_QUOTA", 100)
    pub = _ready(client, h, pid)
    client.post(f"{P}/{pub['id']}/confirm", json={"fingerprint": pub["fingerprint"], "when": "now"}, headers=h)
    r = client.get(f"{P}/{pub['id']}", headers=h).json()
    assert r["status"] == "failed" and "cota" in r["error_message"].lower() and ytfake.init_calls == []
