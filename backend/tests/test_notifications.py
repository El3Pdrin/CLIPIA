import json

from app.core.db import SessionLocal
from app.models import Notification
from app.services.notifications import notify
from tests.conftest import make_user

API = "/api/v1"


def _recv_until(ws, kind, limit=20):
    for _ in range(limit):
        evt = json.loads(ws.receive_text())
        if evt["type"] == kind:
            return evt
    raise AssertionError(f"evento {kind} não recebido")


def _username(client, h):
    return client.get(f"{API}/auth/me", headers=h).json()["profile"]["username"]


def test_list_filters_pagination_and_read(client):
    u, h = make_user()
    s = SessionLocal()
    notify(s, u.id, "follow", "Novo seguidor", dedupe_key="t:1")
    notify(s, u.id, "follow", "Novo seguidor", dedupe_key="t:1")  # duplicada: ignorada
    notify(s, u.id, "job_succeeded", "Clipe pronto")
    notify(s, u.id, "payment_approved", "Pagamento aprovado")
    s.commit()
    s.close()
    data = client.get(f"{API}/notifications", headers=h).json()
    assert data["total"] == 3 and data["unread"] == 3
    assert {i["category"] for i in data["items"]} == {"social", "projects", "billing"}
    page = client.get(f"{API}/notifications", params={"limit": 2, "offset": 2}, headers=h).json()
    assert len(page["items"]) == 1
    social = client.get(f"{API}/notifications", params={"category": "social"}, headers=h).json()
    assert social["total"] == 1 and social["items"][0]["kind"] == "follow"
    assert client.get(f"{API}/notifications", params={"category": "x"}, headers=h).status_code == 422
    nid = social["items"][0]["id"]
    _, h2 = make_user()
    client.post(f"{API}/notifications/{nid}/read", headers=h2)  # não marca notificação alheia
    assert client.get(f"{API}/notifications", params={"unread_only": True}, headers=h).json()["total"] == 3
    client.post(f"{API}/notifications/{nid}/read", headers=h)
    assert client.get(f"{API}/notifications", params={"unread_only": True}, headers=h).json()["total"] == 2
    client.post(f"{API}/notifications/read-all", headers=h)
    assert client.get(f"{API}/notifications", headers=h).json()["unread"] == 0


def test_preferences_respected_and_locked(client):
    u, h = make_user()
    prefs = client.get(f"{API}/notifications/preferences", headers=h).json()["categories"]
    assert all(c["enabled"] for c in prefs)
    assert {c["key"] for c in prefs if c["locked"]} == {"billing", "admin"}
    r = client.patch(f"{API}/notifications/preferences", json={"prefs": {"social": False, "billing": False}}, headers=h).json()
    state = {c["key"]: c["enabled"] for c in r["categories"]}
    assert state["social"] is False and state["billing"] is True
    assert client.patch(f"{API}/notifications/preferences", json={"prefs": {"nope": True}}, headers=h).status_code == 422
    s = SessionLocal()
    notify(s, u.id, "like", "Curtida")
    notify(s, u.id, "payment_approved", "Pagamento aprovado")
    s.commit()
    s.close()
    kinds = [i["kind"] for i in client.get(f"{API}/notifications", headers=h).json()["items"]]
    assert kinds == ["payment_approved"]


def test_realtime_only_after_commit(client):
    u, h = make_user()
    with client.websocket_connect(f"{API}/chat/ws", headers=h) as ws:
        _recv_until(ws, "ready")
        s = SessionLocal()
        notify(s, u.id, "follow", "Descartada")
        s.rollback()
        notify(s, u.id, "follow", "Entregue", "corpo", "/app/comunidade")
        s.commit()
        s.close()
        evt = _recv_until(ws, "notification.created")
        assert evt["notification"]["title"] == "Entregue" and evt["notification"]["category"] == "social"
    s = SessionLocal()
    assert [n.title for n in s.query(Notification).filter_by(user_id=u.id)] == ["Entregue"]
    s.close()


def test_chat_mentions(client):
    ua, ha = make_user()
    ub, hb = make_user()
    uc, hc = make_user()
    name_b, name_c = _username(client, hb), _username(client, hc)
    _username(client, ha)
    room = next(r for r in client.get(f"{API}/chat/rooms", headers=ha).json() if r["slug"] == "geral")
    client.post(f"{API}/chat/blocks/{ua.id}", headers=hc)  # C bloqueou A: sem notificação
    body = f"Oi @{name_b} @{name_b} e @{name_c}, email a@{name_b}.com"
    assert client.post(f"{API}/chat/rooms/{room['id']}/messages", json={"body": body}, headers=ha).status_code in (200, 201)
    nb = client.get(f"{API}/notifications", params={"category": "chat"}, headers=hb).json()
    assert nb["total"] == 1 and nb["items"][0]["kind"] == "chat_mention"
    assert client.get(f"{API}/notifications", params={"category": "chat"}, headers=hc).json()["total"] == 0
    assert client.get(f"{API}/notifications", params={"category": "chat"}, headers=ha).json()["total"] == 0


def test_admin_announcement(client):
    _, h = make_user()
    _, hadm = make_user(role="admin")
    payload = {"title": "Manutenção programada", "body": "Domingo às 2h.", "link": "/app"}
    assert client.post(f"{API}/admin/announcements", json=payload, headers=h).status_code == 403
    assert client.post(f"{API}/admin/announcements", json={**payload, "link": "https://evil.example"},
                       headers=hadm).status_code == 422
    with client.websocket_connect(f"{API}/chat/ws", headers=h) as ws:
        _recv_until(ws, "ready")
        r = client.post(f"{API}/admin/announcements", json=payload, headers=hadm)
        assert r.status_code == 201 and r.json()["recipients"] >= 2
        _recv_until(ws, "notifications.refresh")
    client.patch(f"{API}/notifications/preferences", json={"prefs": {"admin": False}}, headers=h)
    items = client.get(f"{API}/notifications", params={"category": "admin"}, headers=h).json()["items"]
    assert items[0]["title"] == "Manutenção programada"
