from tests.conftest import make_user

API = "/api/v1"


def test_admin_routes_require_admin(client, user):
    _, h = user
    for path in ["/admin/dashboard", "/admin/users", "/admin/jobs", "/admin/incidents", "/admin/payments", "/admin/finance",
                 "/admin/costs", "/admin/providers", "/admin/audit-logs"]:
        assert client.get(f"{API}{path}", headers=h).status_code == 403, path
        assert client.get(f"{API}{path}").status_code == 401
    assert client.post(f"{API}/admin/users/{user[0].id}/credits", json={"amount": 10, "reason": "tentativa indevida"}, headers=h).status_code == 403


def test_admin_dashboard_users_and_credit_adjust(client, admin):
    _, ah = admin
    u, h = make_user(balance=5)
    assert client.get(f"{API}/admin/dashboard", headers=ah).status_code == 200
    users = client.get(f"{API}/admin/users", params={"q": u.email[:5]}, headers=ah).json()
    assert users["total"] == 1 and users["items"][0]["balance"] == 5
    assert client.post(f"{API}/admin/users/{u.id}/credits", json={"amount": 10, "reason": "curto"}, headers=ah).status_code == 422
    hh = {**ah, "Idempotency-Key": "adj-1"}
    r = client.post(f"{API}/admin/users/{u.id}/credits", json={"amount": 10, "reason": "compensação por atendimento"}, headers=hh)
    assert r.status_code == 200 and r.json()["balance"] == 15
    r = client.post(f"{API}/admin/users/{u.id}/credits", json={"amount": 10, "reason": "compensação por atendimento"}, headers=hh)
    assert r.json()["balance"] == 15  # idempotente
    r = client.post(f"{API}/admin/users/{u.id}/credits", json={"amount": -100, "reason": "remoção de créditos indevidos"}, headers=ah)
    assert r.status_code == 400
    r = client.post(f"{API}/admin/users/{u.id}/credits", json={"amount": -15, "reason": "remoção de créditos indevidos"}, headers=ah)
    assert r.json()["balance"] == 0
    detail = client.get(f"{API}/admin/users/{u.id}", headers=ah).json()
    assert len(detail["transactions"]) == 3
    logs = client.get(f"{API}/admin/audit-logs", headers=ah).json()["items"]
    actions = [a["action"] for a in logs]
    assert actions.count("credits.adjust") == 2 and "user.view" in actions


def test_admin_block_unblock_and_refund_rules(client, admin, monkeypatch):
    _, ah = admin
    u, h = make_user(balance=30)
    assert client.post(f"{API}/admin/users/{admin[0].id}/block", json={"reason": "teste próprio"}, headers=ah).status_code == 400
    assert client.post(f"{API}/admin/users/{u.id}/block", json={"reason": "abuso"}, headers=ah).status_code == 200
    assert client.post(f"{API}/admin/users/{u.id}/unblock", json={"reason": "revisado"}, headers=ah).status_code == 200
    # job com falha de usuário não pode ser reembolsado pelo admin
    from app.core.security import create_access_token

    h = {"Authorization": f"Bearer {create_access_token(str(u.id), 'user', 1)}"}
    p = client.post(f"{API}/projects", json={"type": "stories", "title": "Nova história"}, headers=h).json()
    client.post(f"{API}/stories/projects/{p['id']}/script", json={"prompt": "Uma aventura no deserto", "duration_seconds": 30}, headers=h)
    from app.core.errors import ProviderError, UserInputError
    from app.providers import media_ai

    monkeypatch.setattr(media_ai.MockImage, "generate_image", lambda *a, **k: (_ for _ in ()).throw(UserInputError("prompt ruim")))
    j1 = client.post(f"{API}/stories/projects/{p['id']}/generate", headers=h).json()
    assert client.post(f"{API}/admin/jobs/{j1['id']}/refund", json={"reason": "cliente insatisfeito"}, headers=ah).status_code == 400
    client.post(f"{API}/admin/users/{u.id}/credits", json={"amount": 18, "reason": "recarga para teste de incidente"}, headers=ah)
    monkeypatch.setattr(media_ai.MockImage, "generate_image", lambda *a, **k: (_ for _ in ()).throw(ProviderError("down")))
    j2 = client.post(f"{API}/stories/projects/{p['id']}/generate", headers=h).json()
    assert j2["refund_status"] == "refunded"
    r = client.post(f"{API}/admin/jobs/{j2['id']}/refund", json={"reason": "conferência"}, headers=ah).json()
    assert r["refunded"] is False  # já reembolsado: sem duplicidade
    inc = client.get(f"{API}/admin/incidents", headers=ah).json()["items"]
    assert [i["id"] for i in inc] == [j2["id"]] and inc[0]["logs"]
    job = client.get(f"{API}/admin/jobs/{j2['id']}", headers=ah).json()
    assert job["reservation"]["status"] == "refunded"
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == 30
    fin = client.get(f"{API}/admin/finance", headers=ah).json()
    assert fin["credits_consumed"] == 18
    assert client.put(f"{API}/admin/providers/llm", json={"options": {"api_key": "x"}}, headers=ah).status_code == 400
    assert client.put(f"{API}/admin/providers/image", json={"enabled": False}, headers=ah).status_code == 200
    r = client.post(f"{API}/stories/projects/{p['id']}/generate", headers=h)
    assert r.status_code == 503
