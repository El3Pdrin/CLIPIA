from tests.conftest import make_user
from tests.test_community import _publish

API = "/api/v1"
C = f"{API}/community"


def test_moderation_queue_groups_and_requires_admin(client):
    ua, ha = make_user()
    _, hb = make_user()
    _, hc = make_user()
    _, hadm = make_user(role="admin")
    post = _publish(client, ua, ha)
    for h, reason in ((hb, "spam"), (hc, "spam"), (hb, "spam")):  # denúncia repetida do mesmo usuário não duplica
        client.post(f"{C}/reports", json={"target_type": "post", "target_id": post["id"], "reason": reason}, headers=h)
    assert client.get(f"{API}/admin/reports", headers=ha).status_code == 403
    q = client.get(f"{API}/admin/reports", headers=hadm).json()
    item = next(i for i in q["items"] if i["target_id"] == post["id"])
    assert item["report_count"] == 2 and item["reasons"] == {"spam": 2} and item["content"]["status"] == "active"
    assert item["author"]["id"] == str(ua.id) and q["summary"]["post"] >= 1
    assert client.get(f"{API}/admin/reports", params={"target_type": "message"}, headers=hadm).status_code == 200


def test_remove_post_closes_reports_notifies_and_restore(client):
    ua, ha = make_user()
    _, hb = make_user()
    _, hadm = make_user(role="admin")
    post = _publish(client, ua, ha)
    client.post(f"{C}/reports", json={"target_type": "post", "target_id": post["id"], "reason": "ofensivo"}, headers=hb)
    body = {"target_type": "post", "target_id": post["id"], "action": "remove", "reason": "Conteúdo inadequado"}
    r = client.post(f"{API}/admin/reports/resolve", json=body, headers=hadm).json()
    assert r == {"reports_closed": 1, "content_removed": True, "author_blocked": False}
    assert client.get(f"{C}/posts/{post['id']}", headers=hb).status_code == 404
    open_ids = [i["target_id"] for i in client.get(f"{API}/admin/reports", headers=hadm).json()["items"]]
    assert post["id"] not in open_ids
    resolved = client.get(f"{API}/admin/reports", params={"status": "resolved"}, headers=hadm).json()["items"]
    assert any(i["target_id"] == post["id"] for i in resolved)
    notes = client.get(f"{API}/notifications", params={"category": "admin"}, headers=ha).json()["items"]
    assert notes[0]["kind"] == "moderation" and "Conteúdo inadequado" in notes[0]["body"]
    audit = client.get(f"{API}/admin/audit-logs", headers=hadm).json()
    actions = [a["action"] for a in (audit["items"] if isinstance(audit, dict) else audit)]
    assert "moderation.remove" in actions
    assert client.post(f"{API}/admin/community/posts/{post['id']}/restore", json={"reason": "Removida por engano"},
                       headers=hadm).status_code == 204
    assert client.get(f"{C}/posts/{post['id']}", headers=hb).status_code == 200


def test_dismiss_comment_and_remove_message_with_block(client):
    ua, ha = make_user()
    ub, hb = make_user()
    _, hadm = make_user(role="admin")
    post = _publish(client, ua, ha)
    com = client.post(f"{C}/posts/{post['id']}/comments", json={"body": "comentário ok"}, headers=hb).json()
    client.post(f"{C}/reports", json={"target_type": "comment", "target_id": com["id"], "reason": "spam"}, headers=ha)
    d = client.post(f"{API}/admin/reports/resolve", json={"target_type": "comment", "target_id": com["id"], "action": "dismiss",
                                                         "reason": "Sem violação"}, headers=hadm).json()
    assert d["reports_closed"] == 1 and not d["content_removed"]
    room = next(r for r in client.get(f"{API}/chat/rooms", headers=hb).json() if r["slug"] == "geral")
    msg = client.post(f"{API}/chat/rooms/{room['id']}/messages", json={"body": "mensagem ofensiva"}, headers=hb).json()
    client.post(f"{API}/chat/messages/{msg['id']}/report", json={"reason": "assedio"}, headers=ha)
    assert client.get(f"{API}/admin/reports/summary", headers=hadm).json()["message"] >= 1
    r = client.post(f"{API}/admin/reports/resolve", json={"target_type": "message", "target_id": msg["id"], "action": "remove",
                                                         "reason": "Assédio no chat", "block_author": True}, headers=hadm).json()
    assert r["content_removed"] and r["author_blocked"]
    assert client.get(f"{API}/auth/me", headers=hb).status_code == 401  # sessão encerrada pelo bloqueio
    hist = client.get(f"{API}/chat/rooms/{room['id']}/messages", headers=ha).json()["items"]
    assert next(m for m in hist if m["id"] == msg["id"])["removed_by_moderation"]


def test_metrics_and_subscriptions_admin(client):
    _, h = make_user()
    _, hadm = make_user(role="admin")
    plan = client.get(f"{API}/subscriptions/plans").json()[0]
    client.post(f"{API}/subscriptions", json={"plan_id": plan["id"]}, headers=h)
    client.post(f"{API}/subscriptions/mock-charge", headers=h)
    m = client.get(f"{API}/admin/metrics", params={"days": 7}, headers=hadm).json()
    assert len(m["days"]) == 7 and all(len(v) == 7 for v in m["series"].values())
    assert m["series"]["signups"][-1] >= 2
    assert m["totals"]["mrr_cents"] == 0  # assinaturas de teste não entram na receita recorrente
    subs = client.get(f"{API}/admin/subscriptions", params={"status": "active"}, headers=hadm).json()
    assert subs["total"] >= 1 and subs["items"][0]["user"]["email"]
    assert client.get(f"{API}/admin/metrics", headers=h).status_code == 403


def test_pricing_override_applies_and_resets(client):
    _, h = make_user(subscriber=True)
    _, hadm = make_user(role="admin")
    base = client.get(f"{API}/admin/pricing", headers=hadm).json()
    story30 = next(v for v in base["values"] if v["key"] == "PRICE_STORY_30S")
    assert story30["value"] == story30["default"] and not story30["overridden"]
    bad = client.put(f"{API}/admin/pricing", json={"values": {"PRICE_STORY_30S": -1}, "reason": "teste inválido"}, headers=hadm)
    assert bad.status_code == 422
    assert client.put(f"{API}/admin/pricing", json={"values": {"HACK": 1}, "reason": "chave inválida"}, headers=hadm).status_code == 422
    assert client.put(f"{API}/admin/pricing", json={"values": {"PRICE_STORY_30S": 20}, "reason": "reajuste"}, headers=h).status_code == 403
    r = client.put(f"{API}/admin/pricing", json={
        "values": {"PRICE_STORY_30S": 20},
        "packages": [{"id": "unico", "name": "Único", "credits": 50, "price_cents": 900}],
        "reason": "Reajuste de preços"}, headers=hadm).json()
    assert next(v for v in r["values"] if v["key"] == "PRICE_STORY_30S")["value"] == 20 and r["packages_overridden"]
    assert client.get(f"{API}/credits/pricing").json()["story"]["30"] == 20
    assert [p["id"] for p in client.get(f"{API}/credits/packages").json()] == ["unico"]
    pay = client.post(f"{API}/payments/checkout", json={"package_id": "unico", "method": "pix"}, headers=h).json()
    assert pay["amount_cents"] == 900 and pay["credits"] == 50
    dup = client.put(f"{API}/admin/pricing", json={"plans": [
        {"id": "a1", "name": "A", "monthly_credits": 1, "price_cents": 100},
        {"id": "a1", "name": "B", "monthly_credits": 1, "price_cents": 100}], "reason": "ids repetidos"}, headers=hadm)
    assert dup.status_code == 422
    client.put(f"{API}/admin/pricing", json={"values": {"PRICE_STORY_30S": None}, "reset_packages": True,
                                             "reason": "Voltar ao padrão"}, headers=hadm)
    assert client.get(f"{API}/credits/pricing").json()["story"]["30"] == story30["default"]
    assert len(client.get(f"{API}/credits/packages").json()) == len(base["packages"])
