from app.core.db import SessionLocal
from app.core.security import new_reset_token
from app.models import User
from tests.conftest import make_user

API = "/api/v1"


def test_register_login_me(client):
    r = client.post(f"{API}/auth/register", json={"email": "Ana@Test.com", "password": "senha1234", "name": "Ana", "accept_terms": True})
    assert r.status_code == 201, r.text
    assert r.json()["user"]["email"] == "ana@test.com"
    assert r.json()["user"]["balance"] == 0 and r.json()["user"]["welcome_pending"] == 30  # bônus só após confirmar o e-mail
    assert "access_token" in r.cookies
    assert "httponly" in r.headers["set-cookie"].lower()
    r = client.post(f"{API}/auth/login", json={"email": "ana@test.com", "password": "senha1234"})
    assert r.status_code == 200
    me = client.get(f"{API}/auth/me")  # cookie
    assert me.status_code == 200 and me.json()["profile"]["name"] == "Ana"


def test_register_validation(client):
    base = {"email": "b@test.com", "password": "senha1234", "name": "B", "accept_terms": True}
    assert client.post(f"{API}/auth/register", json={**base, "accept_terms": False}).status_code == 422
    assert client.post(f"{API}/auth/register", json={**base, "password": "somenteletras"}).status_code == 422
    assert client.post(f"{API}/auth/register", json={**base, "name": "Bia"}).status_code == 201
    assert client.post(f"{API}/auth/register", json={**base, "name": "Bia"}).status_code == 409


def test_login_wrong_password_and_unauthenticated(client):
    make_user(email="c@test.com")
    assert client.post(f"{API}/auth/login", json={"email": "c@test.com", "password": "errada123"}).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": "x@test.com", "password": "errada123"}).status_code == 401
    assert client.get(f"{API}/auth/me").status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": "Bearer lixo"}).status_code == 401


def test_blocked_user_cannot_use_api(client, admin):
    u, h = make_user()
    _, ah = admin
    assert client.post(f"{API}/admin/users/{u.id}/block", json={"reason": "fraude suspeita"}, headers=ah).status_code == 200
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401  # sessão revogada (token_version)
    assert client.post(f"{API}/auth/login", json={"email": u.email, "password": "senha1234"}).status_code == 403


def test_password_reset(client):
    u, _ = make_user(email="d@test.com")
    assert client.post(f"{API}/auth/password/forgot", json={"email": "d@test.com"}).status_code == 202
    assert client.post(f"{API}/auth/password/forgot", json={"email": "naoexiste@test.com"}).status_code == 202
    raw, hashed = new_reset_token()
    s = SessionLocal()
    db_user = s.get(User, u.id)
    from datetime import timedelta

    from app.models import utcnow
    db_user.reset_token_hash, db_user.reset_token_expires_at = hashed, utcnow() + timedelta(hours=1)
    s.commit()
    s.close()
    assert client.post(f"{API}/auth/password/reset", json={"token": "invalido-123456", "new_password": "nova12345"}).status_code == 400
    assert client.post(f"{API}/auth/password/reset", json={"token": raw, "new_password": "nova12345"}).status_code == 204
    assert client.post(f"{API}/auth/password/reset", json={"token": raw, "new_password": "nova12345"}).status_code == 400
    assert client.post(f"{API}/auth/login", json={"email": "d@test.com", "password": "nova12345"}).status_code == 200


def test_profile_update_and_change_password(client, user):
    _, h = user
    r = client.patch(f"{API}/users/me", json={"name": "Novo Nome"}, headers=h)
    assert r.status_code == 200 and r.json()["profile"]["name"] == "Novo Nome"
    assert client.post(f"{API}/users/me/password", json={"current_password": "errada", "new_password": "outra1234"}, headers=h).status_code == 400
    assert client.post(f"{API}/users/me/password", json={"current_password": "senha1234", "new_password": "outra1234"}, headers=h).status_code == 204
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401  # token antigo invalidado


def test_logout_clears_session_cookie(client):
    client.post(f"{API}/auth/register", json={"email": "sair@test.com", "password": "senha1234", "name": "Sai", "accept_terms": True})
    assert client.get(f"{API}/auth/me").status_code == 200
    r = client.post(f"{API}/auth/logout")
    assert r.status_code == 204 and "access_token=" in r.headers["set-cookie"] and "max-age=0" in r.headers["set-cookie"].lower()
    assert client.get(f"{API}/auth/me").status_code == 401


def _mailbox(monkeypatch):
    """Captura os e-mails; devolve função que extrai o token do último link."""
    from app.services import mailer
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, body)))
    return sent, lambda: sent[-1][1].split("token=")[1].split()[0]


def _reg(client, email):
    r = client.post(f"{API}/auth/register", json={"email": email, "password": "senha1234", "name": "Xu", "accept_terms": True})
    assert r.status_code == 201, r.text
    client.cookies.clear()
    return r.json()["user"], {"Authorization": f"Bearer {r.cookies['access_token']}"}


def test_welcome_credits_once_per_mailbox(client, monkeypatch):
    sent, token = _mailbox(monkeypatch)

    def bonus(email):
        n = len(sent)
        u, h = _reg(client, email)
        assert u["balance"] == 0
        if len(sent) == n:
            assert u["welcome_pending"] == 0
            return 0
        assert client.post(f"{API}/auth/email/verify", json={"token": token()}).status_code == 200
        return client.get(f"{API}/auth/me", headers=h).json()["balance"]

    assert bonus("joao.silva@gmail.com") == 30
    assert bonus("joaosilva+promo@gmail.com") == 0  # mesma caixa de entrada: sem novo bônus
    assert bonus("j.o.a.o.silva@googlemail.com") == 0
    assert bonus("joao.silva@empresa.com") == 30
    assert bonus("joao.silva+2@empresa.com") == 0


def test_email_verification_releases_bonus_once(client, monkeypatch):
    from app.core import security
    sent, token = _mailbox(monkeypatch)
    u, h = _reg(client, "bia@test.com")
    assert sent[0][0] == "bia@test.com" and "/confirmar-email?token=" in sent[0][1]
    t = token()
    # o token do e-mail não serve como sessão, nem a sessão como confirmação
    assert client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {t}"}).status_code == 401
    session = h["Authorization"].split()[1]
    for bad in (session, t[:-3] + "abc", "x" * 30, security.create_email_token(u["id"], "outro@test.com")):
        assert client.post(f"{API}/auth/email/verify", json={"token": bad}).status_code == 400
    assert client.get(f"{API}/auth/me", headers=h).json()["balance"] == 0
    assert client.post(f"{API}/auth/email/verify", json={"token": t}).json() == {"credits_granted": 30}
    assert client.post(f"{API}/auth/email/verify", json={"token": t}).json() == {"credits_granted": 0}
    me = client.get(f"{API}/auth/me", headers=h).json()
    assert me["balance"] == 30 and me["welcome_pending"] == 0
    assert client.post(f"{API}/auth/email/resend", headers=h).status_code == 409
    # expirado
    from datetime import timedelta
    u2, h2 = _reg(client, "caio@test.com")
    expired = security.jwt.encode({"sub": u2["id"], "email": "caio@test.com", "exp": security.datetime.now(security.UTC) - timedelta(hours=1)},
                                  security._email_key(), algorithm="HS256")
    assert client.post(f"{API}/auth/email/verify", json={"token": expired}).status_code == 400
    # reenvio: só autenticado
    assert client.post(f"{API}/auth/email/resend").status_code == 401
    n = len(sent)
    assert client.post(f"{API}/auth/email/resend", headers=h2).status_code == 202 and len(sent) == n + 1


def test_email_bonus_concurrent_confirmations_credit_once(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    _, token = _mailbox(monkeypatch)
    _, h = _reg(client, "dani@test.com")
    t = token()
    with ThreadPoolExecutor(6) as ex:
        codes = list(ex.map(lambda _: client.post(f"{API}/auth/email/verify", json={"token": t}).status_code, range(6)))
    assert 200 in codes
    assert client.get(f"{API}/auth/me", headers=h).json()["balance"] == 30
