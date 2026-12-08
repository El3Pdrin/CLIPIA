import uuid

from app.core.db import SessionLocal
from app.models import CommunityPost, Notification, VideoAsset, VideoProject
from tests.conftest import make_user

API = "/api/v1/community"
UA = {"User-Agent": "Mozilla/5.0"}


def _video(user, kind="render", duration=60.0, ptype="stories"):
    s = SessionLocal()
    p = VideoProject(user_id=user.id, type=ptype, title="Projeto", status="completed", settings={})
    s.add(p)
    s.flush()
    a = VideoAsset(user_id=user.id, project_id=p.id, kind=kind, storage_key=f"users/{user.id}/{uuid.uuid4()}.mp4",
                   content_type="video/mp4", size_bytes=10, duration_seconds=duration)
    s.add(a)
    s.commit()
    ids = p.id, a.id
    s.close()
    return ids


def _publish(client, user, h, **kw):
    pid, aid = _video(user)
    body = {"project_id": str(pid), "asset_id": str(aid), "title": "Meu vídeo", "description": "desc", "category": "video-3d", **kw}
    r = client.post(f"{API}/posts", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_publish_requires_ownership_and_is_explicit(client):
    ua, ha = make_user()
    _, hb = make_user()
    pid, aid = _video(ua)
    body = {"project_id": str(pid), "asset_id": str(aid), "title": "Teste"}
    assert client.post(f"{API}/posts", json=body, headers=hb).status_code == 404
    assert client.get(f"{API}/feed", params={"filter": "recent"}, headers=hb).json()["items"] == []
    assert client.post(f"{API}/posts", json=body, headers=ha).status_code == 201
    assert client.post(f"{API}/posts", json=body, headers=ha).status_code == 409


def test_cannot_publish_source_file(client):
    ua, ha = make_user()
    pid, aid = _video(ua, kind="source", ptype="clips")
    r = client.post(f"{API}/posts", json={"project_id": str(pid), "asset_id": str(aid), "title": "Fonte"}, headers=ha)
    assert r.status_code == 422


def test_feed_filters_and_private_visibility(client):
    ua, ha = make_user()
    _, hb = make_user()
    pub = _publish(client, ua, ha)
    priv = _publish(client, ua, ha, visibility="private")
    ids = [p["id"] for p in client.get(f"{API}/feed", params={"filter": "recent"}, headers=hb).json()["items"]]
    assert pub["id"] in ids and priv["id"] not in ids
    assert client.get(f"{API}/posts/{priv['id']}", headers=hb).status_code == 404
    assert client.get(f"{API}/posts/{priv['id']}", headers=ha).status_code == 200
    for f in ("for_you", "popular", "liked", "viewed", "3d", "clips", "following"):
        assert client.get(f"{API}/feed", params={"filter": f}, headers=hb).status_code == 200
    assert client.get(f"{API}/feed", params={"filter": "3d"}, headers=hb).json()["items"][0]["id"] == pub["id"]
    assert client.get(f"{API}/feed", params={"filter": "clips"}, headers=hb).json()["items"] == []
    assert client.get(f"{API}/posts/{pub['id']}", headers=hb).json()["project_id"] is None


def test_likes_are_unique_and_notify_once(client):
    ua, ha = make_user()
    _, hb = make_user()
    post = _publish(client, ua, ha)
    for _ in range(3):
        r = client.post(f"{API}/posts/{post['id']}/like", headers=hb)
    assert r.json()["like_count"] == 1
    assert client.delete(f"{API}/posts/{post['id']}/like", headers=hb).json()["like_count"] == 0
    assert client.delete(f"{API}/posts/{post['id']}/like", headers=hb).json()["like_count"] == 0
    client.post(f"{API}/posts/{post['id']}/like", headers=hb)
    s = SessionLocal()
    n = s.query(Notification).filter(Notification.user_id == ua.id, Notification.kind == "like").count()
    s.close()
    assert n == 1


def test_view_rules(client):
    ua, ha = make_user()
    _, hb = make_user()
    post = _publish(client, ua, ha)
    url = f"{API}/posts/{post['id']}/view"
    assert client.post(url, json={"watched_seconds": 0.5}, headers={**hb, **UA}).json()["counted"] is False
    assert client.post(url, json={"watched_seconds": 5}, headers={**hb, "User-Agent": "Googlebot"}).json()["counted"] is False
    assert client.post(url, json={"watched_seconds": 5}, headers={**ha, **UA}).json()["counted"] is False  # autor
    assert client.post(url, json={"watched_seconds": 999}, headers={**hb, **UA}).json()["counted"] is False
    r = client.post(url, json={"watched_seconds": 5}, headers={**hb, **UA}).json()
    assert r["counted"] is True and r["view_count"] == 1
    assert client.post(url, json={"watched_seconds": 10}, headers={**hb, **UA}).json()["view_count"] == 1
    assert client.get(f"{API}/posts/{post['id']}", headers=hb).json()["view_count"] == 1


def test_shares_dedupe(client):
    ua, ha = make_user()
    _, hb = make_user()
    post = _publish(client, ua, ha)
    a = client.post(f"{API}/posts/{post['id']}/share", json={"channel": "link"}, headers=hb).json()
    b = client.post(f"{API}/posts/{post['id']}/share", json={"channel": "whatsapp"}, headers=hb).json()
    assert a["counted"] and not b["counted"] and b["share_count"] == 1 and b["url"].endswith(post["id"])


def test_comments_replies_delete_and_permissions(client):
    ua, ha = make_user()
    ub, hb = make_user()
    _, hc = make_user()
    _, hadm = make_user(role="admin")
    post = _publish(client, ua, ha)
    c = client.post(f"{API}/posts/{post['id']}/comments", json={"body": "Muito bom!"}, headers=hb).json()
    r = client.post(f"{API}/posts/{post['id']}/comments", json={"body": "Valeu", "parent_id": c["id"]}, headers=ha).json()
    assert r["parent_id"] == c["id"]
    lst = client.get(f"{API}/posts/{post['id']}/comments", headers=hc).json()
    assert lst["total"] == 1 and lst["items"][0]["reply_count"] == 1
    assert client.get(f"{API}/comments/{c['id']}/replies", headers=hc).json()["total"] == 1
    assert client.delete(f"{API}/comments/{c['id']}", headers=hc).status_code == 403
    client.post(f"{API}/comments/{c['id']}/like", headers=hc)
    client.post(f"{API}/comments/{c['id']}/like", headers=hc)
    assert client.get(f"{API}/posts/{post['id']}/comments", headers=hc).json()["items"][0]["like_count"] == 1
    assert client.delete(f"{API}/comments/{c['id']}", headers=hb).status_code == 204
    item = client.get(f"{API}/posts/{post['id']}/comments", headers=hc).json()["items"][0]
    assert item["deleted"] and item["body"] == ""
    assert client.delete(f"{API}/comments/{r['id']}", headers=hadm).status_code == 204
    assert client.get(f"{API}/posts/{post['id']}", headers=hc).json()["comment_count"] == 0
    assert client.post(f"{API}/posts/{post['id']}/comments", json={"body": "   "}, headers=hb).status_code == 422


def test_follow_profile_and_privacy(client):
    ua, ha = make_user()
    _, hb = make_user()
    me_a = client.get("/api/v1/auth/me", headers=ha).json()
    username = me_a["profile"]["username"]
    assert username
    _publish(client, ua, ha)
    for _ in range(2):
        assert client.post(f"{API}/profiles/{username}/follow", headers=hb).json()["followers"] == 1
    prof = client.get(f"{API}/profiles/{username}", headers=hb).json()
    assert prof["is_following"] and prof["posts"] == 1 and "email" not in prof
    assert client.post(f"{API}/profiles/{username}/follow", headers=ha).status_code == 422
    ids = client.get(f"{API}/feed", params={"filter": "following"}, headers=hb).json()["items"]
    assert len(ids) == 1
    assert client.delete(f"{API}/profiles/{username}/follow", headers=hb).json()["followers"] == 0
    client.patch("/api/v1/users/me", json={"is_public": False}, headers=ha)
    assert client.get(f"{API}/profiles/{username}/posts", headers=hb).json()["private"] is True


def test_username_rules(client):
    _, ha = make_user()
    _, hb = make_user()
    assert client.patch("/api/v1/users/me", json={"username": "criador_top"}, headers=ha).status_code == 200
    assert client.patch("/api/v1/users/me", json={"username": "criador_top"}, headers=hb).status_code == 409
    assert client.patch("/api/v1/users/me", json={"username": "Admin"}, headers=hb).status_code == 409
    assert client.patch("/api/v1/users/me", json={"username": "a b!"}, headers=hb).status_code == 422


def test_remove_post_keeps_project_file_and_admin_moderation(client):
    ua, ha = make_user()
    _, hb = make_user()
    _, hadm = make_user(role="admin")
    post = _publish(client, ua, ha)
    assert client.delete(f"{API}/posts/{post['id']}", headers=hb).status_code == 404
    assert client.delete(f"{API}/posts/{post['id']}", headers=hadm).status_code == 204
    assert client.get(f"{API}/posts/{post['id']}", headers=hb).status_code == 404
    assert client.post(f"{API}/posts/{post['id']}/like", headers=ha).status_code == 409
    other = _publish(client, ua, ha)
    assert client.delete(f"{API}/posts/{other['id']}", headers=ha).status_code == 204
    s = SessionLocal()
    assert s.get(CommunityPost, uuid.UUID(other["id"])) is None
    assert s.query(VideoAsset).filter(VideoAsset.user_id == ua.id).count() == 2
    s.close()


def test_social_actions_do_not_consume_credits(client):
    ua, ha = make_user(balance=50)
    _, hb = make_user(balance=50)
    post = _publish(client, ua, ha)
    client.post(f"{API}/posts/{post['id']}/like", headers=hb)
    client.post(f"{API}/posts/{post['id']}/comments", json={"body": "oi"}, headers=hb)
    client.post(f"{API}/reports", json={"target_type": "post", "target_id": post["id"], "reason": "spam"}, headers=hb)
    assert client.get("/api/v1/credits/wallet", headers=ha).json()["balance"] == 50
    assert client.get("/api/v1/credits/wallet", headers=hb).json()["balance"] == 50


def test_library_published_filter(client):
    ua, ha = make_user()
    _publish(client, ua, ha)
    _video(ua)
    assert client.get("/api/v1/projects", params={"published": "true"}, headers=ha).json()["total"] == 1
    assert client.get("/api/v1/projects", params={"published": "false"}, headers=ha).json()["total"] == 1
