import base64
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import Notification, YoutubeChannel, YoutubeChannelCredential, utcnow
from app.services import youtube as yt
from tests.conftest import make_user

API = "/api/v1"
FRONT = get_settings().FRONTEND_URL.rstrip("/")


class FakeFernet:
    """Duplo de teste reversível (o ambiente de teste pode não ter `cryptography`)."""

    def encrypt(self, b: bytes) -> bytes:
        return b"enc:" + base64.b64encode(b)

    def decrypt(self, b: bytes) -> bytes:
        assert b.startswith(b"enc:")
        return base64.b64decode(b[4:])


def _resp(status: int, body: dict) -> httpx.Response:
    return httpx.Response(status, json=body, request=httpx.Request("GET", "https://x"))


CHANNEL_ITEM = {
    "id": "UCabc",
    "snippet": {"title": "Canal Real", "description": "desc", "customUrl": "@canalreal",
                "thumbnails": {"medium": {"url": "https://yt3.ggpht.com/a.jpg"}}},
    "statistics": {"subscriberCount": "1500", "viewCount": "90000", "videoCount": "42", "hiddenSubscriberCount": False},
}


@pytest.fixture
def google(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setattr(s, "GOOGLE_CLIENT_SECRET", "secret")
    monkeypatch.setattr(yt, "_fernet", lambda: FakeFernet())
    calls = {"post": [], "get": [], "token": {"access_token": "AT1", "refresh_token": "RT1", "expires_in": 3600,
                                                "scope": yt.SCOPE_READONLY}, "items": [CHANNEL_ITEM], "get_status": 200}

    def post(url, data):
        calls["post"].append((url, data))
        if url == yt.REVOKE_URL:
            return _resp(200, {})
        if isinstance(calls["token"], httpx.Response):
            return calls["token"]
        return _resp(200, calls["token"])

    def get(url, params, token):
        calls["get"].append((params, token))
        return _resp(calls["get_status"], {"items": calls["items"]})

    monkeypatch.setattr(yt, "_post", post)
    monkeypatch.setattr(yt, "_get", get)
    return calls


def _connect(client, headers, code="CODE"):
    r = client.post(f"{API}/youtube/channels/connect", headers=headers)
    assert r.status_code == 200, r.text
    url = urlparse(r.json()["authorization_url"])
    q = parse_qs(url.query)
    verifier = r.cookies.get(yt.VERIFIER_COOKIE)
    assert verifier and "httponly" in r.headers["set-cookie"].lower()
    client.cookies.set(yt.VERIFIER_COOKIE, verifier)
    cb = client.get(f"{API}/youtube/oauth/callback", params={"code": code, "state": q["state"][0]},
                    headers=headers, follow_redirects=False)
    client.cookies.clear()
    return q, cb


def test_unavailable_without_google_credentials(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "GOOGLE_CLIENT_ID", None)
    _, h = make_user()
    d = client.get(f"{API}/youtube/channels", headers=h).json()
    assert d["available"] is False and d["reason"] == "not_configured" and d["items"] == []
    assert client.post(f"{API}/youtube/channels/connect", headers=h).status_code == 503


def test_connect_flow_stores_encrypted_tokens_and_never_exposes_them(client, google):
    u, h = make_user()
    q, cb = _connect(client, h)
    assert q["scope"] == [yt.SCOPE_READONLY]
    assert q["access_type"] == ["offline"] and q["code_challenge_method"] == ["S256"]
    assert cb.status_code == 303 and cb.headers["location"] == f"{FRONT}/app/youtube/canais?conectado=1"
    token_call = google["post"][0][1]
    assert token_call["code"] == "CODE" and token_call["code_verifier"]

    with SessionLocal() as db:
        ch = db.query(YoutubeChannel).filter_by(user_id=u.id).one()
        cred = db.query(YoutubeChannelCredential).filter_by(channel_id=ch.id).one()
        assert ch.title == "Canal Real" and ch.subscriber_count == 1500 and ch.is_default and ch.status == "active"
        assert cred.refresh_token_enc != "RT1" and "RT1" not in cred.refresh_token_enc
        assert yt.decrypt(cred.refresh_token_enc) == "RT1"

    d = client.get(f"{API}/youtube/channels", headers=h).json()
    assert d["available"] is True and len(d["items"]) == 1
    assert "RT1" not in str(d) and "AT1" not in str(d) and "enc:" not in str(d)
    ov = client.get(f"{API}/youtube/overview", headers=h).json()["stats"]
    assert ov["channels_connected"] == 1 and ov["total_subscribers"] == 1500 and ov["total_views"] == 90000


def test_state_bound_to_user_and_verifier(client, google):
    _, ha = make_user()
    _, hb = make_user()
    r = client.post(f"{API}/youtube/channels/connect", headers=ha)
    state = parse_qs(urlparse(r.json()["authorization_url"]).query)["state"][0]
    client.cookies.set(yt.VERIFIER_COOKIE, r.cookies.get(yt.VERIFIER_COOKIE))
    cb = client.get(f"{API}/youtube/oauth/callback", params={"code": "C", "state": state}, headers=hb, follow_redirects=False)
    assert cb.headers["location"].endswith("erro=estado")
    client.cookies.set(yt.VERIFIER_COOKIE, "outro")
    cb = client.get(f"{API}/youtube/oauth/callback", params={"code": "C", "state": state}, headers=ha, follow_redirects=False)
    assert cb.headers["location"].endswith("erro=estado")
    client.cookies.clear()
    cb = client.get(f"{API}/youtube/oauth/callback", params={"code": "C", "state": state}, follow_redirects=False)
    assert cb.headers["location"].endswith("erro=sessao")
    assert google["post"] == []  # nenhuma troca de código com estado inválido


def test_callback_errors_are_mapped(client, google):
    _, h = make_user()
    cb = client.get(f"{API}/youtube/oauth/callback", params={"error": "access_denied"}, headers=h, follow_redirects=False)
    assert cb.headers["location"].endswith("erro=negado")
    google["token"]["scope"] = "openid"
    assert _connect(client, h)[1].headers["location"].endswith("erro=escopo")
    google["token"]["scope"] = yt.SCOPE_READONLY
    google["items"] = []
    assert _connect(client, h)[1].headers["location"].endswith("erro=sem_canal")
    google["token"] = _resp(400, {"error": "invalid_grant"})
    assert _connect(client, h)[1].headers["location"].endswith("erro=negado")
    with SessionLocal() as db:
        assert db.query(YoutubeChannel).count() == 0


def test_isolation_between_users(client, google):
    _, ha = make_user()
    _, hb = make_user()
    _connect(client, ha)
    cid = client.get(f"{API}/youtube/channels", headers=ha).json()["items"][0]["id"]
    assert client.get(f"{API}/youtube/channels", headers=hb).json()["items"] == []
    assert client.post(f"{API}/youtube/channels/{cid}/sync", headers=hb).status_code == 404
    assert client.post(f"{API}/youtube/channels/{cid}/default", headers=hb).status_code == 404
    assert client.delete(f"{API}/youtube/channels/{cid}", headers=hb).status_code == 404


def test_sync_refreshes_expired_token_and_updates_stats(client, google):
    u, h = make_user()
    _connect(client, h)
    with SessionLocal() as db:
        ch = db.query(YoutubeChannel).filter_by(user_id=u.id).one()
        cred = db.query(YoutubeChannelCredential).filter_by(channel_id=ch.id).one()
        cred.access_token_expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
        cid = str(ch.id)
    google["token"] = {"access_token": "AT2", "expires_in": 3600}
    google["items"] = [{**CHANNEL_ITEM, "statistics": {**CHANNEL_ITEM["statistics"], "subscriberCount": "1600"}}]
    r = client.post(f"{API}/youtube/channels/{cid}/sync", headers=h)
    assert r.status_code == 200 and r.json()["subscriber_count"] == 1600
    assert google["post"][-1][1]["grant_type"] == "refresh_token" and google["get"][-1][1] == "AT2"
    assert client.post(f"{API}/youtube/channels/{cid}/sync", headers=h).status_code == 429


def test_revoked_authorization_marks_channel_and_notifies(client, google):
    u, h = make_user()
    _connect(client, h)
    google["get_status"] = 401
    cid = client.get(f"{API}/youtube/channels", headers=h).json()["items"][0]["id"]
    with SessionLocal() as db:
        ch = db.get(YoutubeChannel, __import__("uuid").UUID(cid))
        yt.sync_channel(db, ch)
        db.commit()
    d = client.get(f"{API}/youtube/channels", headers=h).json()["items"][0]
    assert d["status"] == "token_expired" and d["last_error"]
    with SessionLocal() as db:
        assert db.query(Notification).filter_by(user_id=u.id, kind="youtube_channel").count() == 1
    ov = client.get(f"{API}/youtube/overview", headers=h).json()["stats"]
    assert ov["channels_connected"] == 0 and ov["channels_attention"] == 1


def test_disconnect_revokes_and_deletes_credentials(client, google):
    u, h = make_user()
    _connect(client, h)
    cid = client.get(f"{API}/youtube/channels", headers=h).json()["items"][0]["id"]
    assert client.delete(f"{API}/youtube/channels/{cid}", headers=h).status_code == 204
    assert google["post"][-1] == (yt.REVOKE_URL, {"token": "RT1"})
    with SessionLocal() as db:
        assert db.query(YoutubeChannelCredential).count() == 0
        assert db.query(YoutubeChannel).filter_by(user_id=u.id).one().status == "disconnected"
    assert client.get(f"{API}/youtube/channels", headers=h).json()["items"] == []
    # reconectar reativa o mesmo canal (sem duplicar)
    assert _connect(client, h)[1].headers["location"].endswith("conectado=1")
    with SessionLocal() as db:
        assert db.query(YoutubeChannel).filter_by(user_id=u.id).count() == 1


def test_real_fernet_roundtrip():
    pytest.importorskip("cryptography")
    token = yt.encrypt("refresh-token-xyz")
    assert token != "refresh-token-xyz" and yt.decrypt(token) == "refresh-token-xyz"


def test_production_requires_encryption_key(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ENV", "production")
    monkeypatch.setattr(s, "GOOGLE_CLIENT_ID", "x")
    monkeypatch.setattr(s, "TOKEN_ENCRYPTION_KEY", None)
    assert any("TOKEN_ENCRYPTION_KEY" in e for e in s.production_errors())
