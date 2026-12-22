from sqlalchemy import select

from app.models import CreditTransaction, User, UserOnboarding

URL = "/api/v1/users/me/onboarding"
FULL = {"usage": "pessoal", "goals": ["videos", "cortes"], "tools": ["clips"], "difficulty": "custos"}


def _register(client, email="novo@example.com", name="Pessoa Nova"):
    r = client.post("/api/v1/auth/register", json={"email": email, "password": "senha12345", "name": name, "accept_terms": True})
    assert r.status_code == 201, r.text
    return r.json()["user"]


def test_new_account_is_pending_until_completed_and_survives_new_login(client):
    assert _register(client)["onboarding_pending"] is True
    assert client.patch(URL, json={"step": 3, "answers": {"usage": "pessoal", "goals": ["videos", "cortes", "videos"]}}).status_code == 200
    client.post("/api/v1/auth/logout")
    user = client.post("/api/v1/auth/login", json={"email": "novo@example.com", "password": "senha12345"}).json()["user"]
    assert user["onboarding_pending"] is True
    data = client.get(URL).json()
    assert data["step"] == 3 and data["answers"]["goals"] == ["videos", "cortes"] and data["completed_at"] is None

    r = client.post(f"{URL}/complete", json={})
    assert r.status_code == 422 and "ferramentas" in r.json()["detail"]
    client.patch(URL, json={"answers": {"tools": ["clips"], "difficulty": "custos"}})
    assert client.get(URL).json()["answers"]["usage"] == "pessoal"  # envio parcial preserva o resto
    done = client.post(f"{URL}/complete", json={}).json()
    assert done["pending"] is False and done["completed_at"]
    assert client.post(f"{URL}/complete", json={}).json()["completed_at"][:19] == done["completed_at"][:19]
    assert client.get("/api/v1/auth/me").json()["onboarding_pending"] is False


def test_existing_account_never_sees_onboarding_even_after_saving_preferences(client, db):
    _register(client)
    db.delete(db.scalar(select(UserOnboarding)))  # conta criada antes do recurso
    db.commit()
    assert client.get("/api/v1/auth/me").json()["onboarding_pending"] is False
    assert client.get(URL).json()["pending"] is False
    assert client.patch(URL, json={"answers": {"usage": "empresa"}}).json()["answers"]["usage"] == "empresa"
    assert client.get("/api/v1/auth/me").json()["onboarding_pending"] is False


def test_invalid_answers_are_rejected_and_source_other_is_cleared(client):
    _register(client)
    assert client.patch(URL, json={"answers": {"tools": ["ferramenta-inexistente"]}}).status_code == 422
    assert client.patch(URL, json={"step": 8}).status_code == 422
    assert client.patch(URL, json={"answers": {"source": "outro", "source_other": "  Um   evento "}}).json()["answers"]["source_other"] == "Um evento"
    assert client.patch(URL, json={"answers": {"source": "google"}}).json()["answers"]["source_other"] is None


def test_terms_kept_from_register_and_required_when_absent(client, db):
    _register(client)
    client.patch(URL, json={"answers": FULL})
    user = db.scalar(select(User))
    user.terms_accepted_at = None
    db.commit()
    assert client.post(f"{URL}/complete", json={}).status_code == 422
    assert client.post(f"{URL}/complete", json={"accept_terms": True}).json()["terms_accepted_at"]


def test_promo_code_never_grants_credits(client, db):
    _register(client)
    assert client.post(f"{URL}/promo", json={"code": "GANHE70"}).status_code == 404
    assert db.scalars(select(CreditTransaction)).all() == []


def test_username_availability_uses_the_same_rules(client):
    _register(client, "a@example.com", "Ana Um")
    taken = client.get("/api/v1/auth/me").json()["profile"]["username"]
    _register(client, "b@example.com", "Bia Dois")
    check = lambda u: client.get("/api/v1/users/me/username-available", params={"username": u}).json()["available"]  # noqa: E731
    assert check("nome_livre") is True
    assert check(taken) is False and check("ab") is False and check("com espaço") is False


def test_requires_login(client):
    assert client.get(URL).status_code == 401
