import io
import json

import pytest
from PIL import Image

from app.core import ratelimit
from app.services.realtime import hub
from tests.conftest import make_user

API = "/api/v1/chat"


def _room(client, h, slug="geral"):
    return next(r for r in client.get(f"{API}/rooms", headers=h).json() if r["slug"] == slug)


def _recv_until(ws, kind, limit=20):
    for _ in range(limit):
        evt = json.loads(ws.receive_text())
        if evt["type"] == kind:
            return evt
    raise AssertionError(f"evento {kind} não recebido")


def test_default_rooms_seeded(client):
    _, h = make_user()
    slugs = {r["slug"] for r in client.get(f"{API}/rooms", headers=h).json()}
    assert {"geral", "criacao-de-clipes", "animacao-3d", "inteligencia-artificial", "ajuda-e-suporte", "ideias-e-sugestoes"} <= slugs
    assert client.get(f"{API}/rooms").status_code == 401


def test_send_history_reply_edit_delete(client):
    ua, ha = make_user()
    _, hb = make_user()
    room = _room(client, ha)
    m1 = client.post(f"{API}/rooms/{room['id']}/messages", json={"body": "Olá pessoal"}, headers=ha).json()
    m2 = client.post(f"{API}/rooms/{room['id']}/messages", json={"body": "Oi!", "reply_to_id": m1["id"]}, headers=hb).json()
    assert m2["reply_to"]["id"] == m1["id"] and m2["reply_to"]["body"] == "Olá pessoal"
    hist = client.get(f"{API}/rooms/{room['id']}/messages", headers=hb).json()
    assert [m["id"] for m in hist["items"]] == [m1["id"], m2["id"]] and hist["has_more"] is False
    older = client.get(f"{API}/rooms/{room['id']}/messages", params={"before": m2["id"]}, headers=hb).json()
    assert [m["id"] for m in older["items"]] == [m1["id"]]
    assert client.patch(f"{API}/messages/{m1['id']}", json={"body": "hack"}, headers=hb).status_code == 403
    e = client.patch(f"{API}/messages/{m1['id']}", json={"body": "Olá pessoal (editado)"}, headers=ha).json()
    assert e["edited_at"] and e["body"].endswith("(editado)")
    assert client.delete(f"{API}/messages/{m1['id']}", headers=hb).status_code == 403
    d = client.delete(f"{API}/messages/{m1['id']}", headers=ha).json()
    assert d["deleted"] and d["body"] == ""
    assert client.get(f"{API}/rooms/{room['id']}/messages", headers=hb).json()["items"][1]["reply_to"]["deleted"]


def test_admin_moderation_and_rooms(client):
    _, h = make_user()
    _, hadm = make_user(role="admin")
    room = _room(client, h)
    m = client.post(f"{API}/rooms/{room['id']}/messages", json={"body": "spam"}, headers=h).json()
    assert client.delete(f"{API}/messages/{m['id']}", headers=hadm).json()["removed_by_moderation"]
    assert client.post(f"{API}/rooms", json={"name": "Nova sala"}, headers=h).status_code == 403
    new = client.post(f"{API}/rooms", json={"name": "Lançamentos", "icon": "rocket", "access": "readonly"}, headers=hadm).json()
    assert new["slug"] == "lancamentos"
    assert client.post(f"{API}/rooms/{new['id']}/messages", json={"body": "oi"}, headers=h).status_code == 403
    assert client.post(f"{API}/rooms/{new['id']}/messages", json={"body": "Novidade!"}, headers=hadm).status_code == 201
    client.patch(f"{API}/rooms/{room['id']}", json={"is_archived": True}, headers=hadm)
    assert client.post(f"{API}/rooms/{room['id']}/messages", json={"body": "oi"}, headers=h).status_code == 403
    assert client.get(f"{API}/rooms/{room['id']}/messages", headers=h).status_code == 200
    assert client.delete(f"{API}/rooms/{new['id']}", headers=hadm).status_code == 204
    assert all(r["id"] != new["id"] for r in client.get(f"{API}/rooms", headers=h).json())


def test_reactions_toggle_and_validation(client):
    ua, ha = make_user()
    _, hb = make_user()
    room = _room(client, ha)
    m = client.post(f"{API}/rooms/{room['id']}/messages", json={"body": "Reaja"}, headers=ha).json()
    r = client.post(f"{API}/messages/{m['id']}/reactions", json={"emoji": "🔥"}, headers=hb).json()
    assert r["reactions"] == [{"emoji": "🔥", "count": 1, "user_ids": [r["reactions"][0]["user_ids"][0]]}]
    assert client.post(f"{API}/messages/{m['id']}/reactions", json={"emoji": "🔥"}, headers=hb).json()["reactions"] == []
    assert client.post(f"{API}/messages/{m['id']}/reactions", json={"emoji": "💩"}, headers=hb).status_code == 422


def test_unread_counts_and_read_pointer(client):
    _, ha = make_user()
    _, hb = make_user()
    room = _room(client, ha)
    client.post(f"{API}/rooms/{room['id']}/read", headers=hb)
    for t in ("um", "dois", "três"):
        client.post(f"{API}/rooms/{room['id']}/messages", json={"body": t}, headers=ha)
    assert _room(client, hb)["unread_count"] == 3
    assert _room(client, ha)["unread_count"] == 0
    client.post(f"{API}/rooms/{room['id']}/read", headers=hb)
    assert _room(client, hb)["unread_count"] == 0


def test_spam_controls(client, monkeypatch):
    _, h = make_user()
    room = _room(client, h)
    url = f"{API}/rooms/{room['id']}/messages"
    assert client.post(url, json={"body": "igual"}, headers=h).status_code == 201
    assert client.post(url, json={"body": "igual"}, headers=h).status_code == 429
    links = " ".join(f"https://x{i}.com" for i in range(6))
    assert client.post(url, json={"body": links}, headers=h).status_code == 422
    assert client.post(url, json={"body": "   "}, headers=h).status_code == 422
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(get_settings(), "CHAT_MESSAGES_PER_MINUTE", 2)
    ratelimit.reset()
    codes = [client.post(url, json={"body": f"msg {i}"}, headers=h).status_code for i in range(4)]
    assert codes[:2] == [201, 201] and 429 in codes[2:]
    ratelimit.reset()


def _png(w=8, h=8):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (139, 92, 246)).save(buf, format="PNG")
    return buf.getvalue()


def test_attachments_validation_and_ownership(client):
    _, ha = make_user()
    _, hb = make_user()
    room = _room(client, ha)
    up = f"{API}/rooms/{room['id']}/attachments"
    bad = client.post(up, files={"file": ("x.png", b"<script>alert(1)</script>", "image/png")}, headers=ha)
    assert bad.status_code == 422
    att = client.post(up, files={"file": ("foto.png", _png(), "image/png")}, headers=ha).json()
    assert att["kind"] == "image" and att["width"] == 8
    vid = client.post(up, files={"file": ("v.mp4", b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100, "video/mp4")}, headers=ha).json()
    assert vid["kind"] == "video"
    url = f"{API}/rooms/{room['id']}/messages"
    assert client.post(url, json={"attachment_ids": [att["id"]]}, headers=hb).status_code == 422  # anexo de outro usuário
    m = client.post(url, json={"body": "", "attachment_ids": [att["id"], vid["id"]]}, headers=ha).json()
    assert len(m["attachments"]) == 2 and m["attachments"][0]["url"]
    assert client.post(url, json={"body": "de novo", "attachment_ids": [att["id"]]}, headers=ha).status_code == 422


def test_blocks_and_reports(client):
    ua, ha = make_user()
    ub, hb = make_user()
    room = _room(client, ha)
    m = client.post(f"{API}/rooms/{room['id']}/messages", json={"body": "chato"}, headers=hb).json()
    assert client.post(f"{API}/messages/{m['id']}/report", json={"reason": "spam"}, headers=ha).status_code == 204
    assert client.post(f"{API}/messages/{m['id']}/report", json={"reason": "spam"}, headers=ha).status_code == 204
    assert client.post(f"{API}/messages/{m['id']}/report", json={"reason": "spam"}, headers=hb).status_code == 422
    client.post(f"{API}/rooms/{room['id']}/read", headers=ha)
    client.post(f"{API}/blocks/{ub.id}", headers=ha)
    client.post(f"{API}/rooms/{room['id']}/messages", json={"body": "mais uma"}, headers=hb)
    assert _room(client, ha)["unread_count"] == 0
    assert client.get(f"{API}/blocks", headers=ha).json()["items"][0]["id"] == str(ub.id)
    assert client.post(f"{API}/blocks/{ua.id}", headers=ha).status_code == 422
    client.delete(f"{API}/blocks/{ub.id}", headers=ha)
    assert client.get(f"{API}/blocks", headers=ha).json()["items"] == []


def test_chat_does_not_consume_credits(client):
    _, h = make_user(balance=30)
    room = _room(client, h)
    client.post(f"{API}/rooms/{room['id']}/messages", json={"body": "grátis"}, headers=h)
    assert client.get("/api/v1/credits/wallet", headers=h).json()["balance"] == 30


def test_websocket_realtime_presence_and_auth(client):
    ua, ha = make_user()
    _, hb = make_user()
    room = _room(client, ha)
    with pytest.raises(Exception):
        with client.websocket_connect(f"{API}/ws") as ws:
            ws.receive_text()
    with pytest.raises(Exception):
        with client.websocket_connect(f"{API}/ws", headers={**ha, "origin": "https://evil.example"}) as ws:
            ws.receive_text()
    with client.websocket_connect(f"{API}/ws", headers=ha) as ws:
        assert _recv_until(ws, "ready")["user_id"] == str(ua.id)
        ws.send_text(json.dumps({"type": "subscribe", "room_id": room["id"]}))
        _recv_until(ws, "subscribed")
        assert _recv_until(ws, "presence")["online_count"] == 1
        assert str(ua.id) in hub.online_users(room["id"])
        online = client.get(f"{API}/rooms/{room['id']}/online", headers=hb).json()["items"]
        assert [o["id"] for o in online] == [str(ua.id)]
        sent = client.post(f"{API}/rooms/{room['id']}/messages", json={"body": "tempo real"}, headers=hb).json()
        evt = _recv_until(ws, "message.created")
        assert evt["message"]["id"] == sent["id"] and evt["message"]["body"] == "tempo real"
        client.post(f"{API}/messages/{sent['id']}/reactions", json={"emoji": "👍"}, headers=ha)
        assert _recv_until(ws, "reaction.updated")["message"]["reactions"][0]["emoji"] == "👍"
        client.delete(f"{API}/messages/{sent['id']}", headers=hb)
        assert _recv_until(ws, "message.deleted")["message"]["deleted"] is True
        ws.send_text(json.dumps({"type": "ping", "t": 1}))
        assert _recv_until(ws, "pong")["t"] == 1
    assert str(ua.id) not in hub.online_users(room["id"])
