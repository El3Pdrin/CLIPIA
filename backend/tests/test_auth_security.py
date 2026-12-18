"""FASE 3 — autenticação e segurança: e-mail de redefinição, revogação no logout, força bruta, enumeração,
limite do bcrypt, token fora do corpo, comunidade e pré-visualização de links (SSRF)."""
import socket
import uuid

import httpx
import pytest

from app.core import ratelimit
from app.core.config import Settings, get_settings
from app.core.db import SessionLocal
from app.models import CommunityPost, User
from app.services import chat, mailer
from tests.conftest import make_user
from tests.test_community import _publish

API = "/api/v1"
REG = {"password": "senha1234", "name": "Teste", "accept_terms": True}


@pytest.fixture
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)) or True)
    return sent


@pytest.fixture
def limits(monkeypatch):
    """Liga o rate limit (desligado nos testes) com contadores zerados."""
    s = get_settings()
    monkeypatch.setattr(s, "RATE_LIMIT_ENABLED", True)
    ratelimit.reset()
    yield s
    ratelimit.reset()


# ---------------------------------------------------------------- S1 recuperação de senha
def test_forgot_password_sends_real_email_with_working_link(client, mails):
    make_user(email="esqueci@test.com")
    r = client.post(f"{API}/auth/password/forgot", json={"email": "esqueci@test.com"})
    assert r.status_code == 202
    assert len(mails) == 1 and mails[0][0] == "esqueci@test.com" and "/redefinir-senha?token=" in mails[0][2]
    token = mails[0][2].split("token=")[1].split()[0]
    assert client.post(f"{API}/auth/password/reset", json={"token": token, "new_password": "novaSenha9"}).status_code == 204
    assert client.post(f"{API}/auth/login", json={"email": "esqueci@test.com", "password": "novaSenha9"}).status_code == 200


def test_forgot_password_unknown_email_same_response_and_no_email(client, mails):
    make_user(email="existe@test.com")
    a = client.post(f"{API}/auth/password/forgot", json={"email": "existe@test.com"})
    b = client.post(f"{API}/auth/password/forgot", json={"email": "ninguem@test.com"})
    assert (a.status_code, a.json()) == (b.status_code, b.json())
    assert [m[0] for m in mails] == ["existe@test.com"]


def test_production_requires_smtp():
    base = dict(ENV="production", _env_file=None)
    assert any("SMTP_HOST" in e for e in Settings(**base).production_errors())
    ok = Settings(**base, SMTP_HOST="smtp.x.com", SMTP_FROM="a@x.com")
    assert not any("SMTP" in e for e in ok.production_errors())


# ---------------------------------------------------------------- S3 logout revoga / S8 token fora do corpo
def test_login_and_register_do_not_return_token_in_body(client):
    r = client.post(f"{API}/auth/register", json={"email": "corpo@test.com", **REG})
    assert r.status_code == 201 and "access_token" not in r.json() and "access_token=" in r.headers["set-cookie"]
    r = client.post(f"{API}/auth/login", json={"email": "corpo@test.com", "password": "senha1234"})
    assert r.status_code == 200 and "access_token" not in r.json() and "httponly" in r.headers["set-cookie"].lower()


def test_logout_revokes_token_on_server(client):
    _, h = make_user(email="sair@test.com")
    assert client.get(f"{API}/auth/me", headers=h).status_code == 200
    assert client.post(f"{API}/auth/logout", headers=h).status_code == 204
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401  # cópia do token não vale mais
    assert client.post(f"{API}/auth/logout", headers=h).status_code == 204  # repetir é inofensivo
    assert client.post(f"{API}/auth/logout").status_code == 204  # sem sessão também


def test_logout_with_invalid_token_does_not_fail(client):
    assert client.post(f"{API}/auth/logout", headers={"Authorization": "Bearer lixo"}).status_code == 204


# ---------------------------------------------------------------- S5 força bruta por conta
def test_login_limited_per_account_even_from_other_ips(client, limits, monkeypatch):
    monkeypatch.setattr(limits, "RATE_LIMIT_AUTH_PER_MINUTE", 1000)  # isola o limite por conta do limite por IP
    monkeypatch.setattr(limits, "LOGIN_ACCOUNT_MAX_ATTEMPTS", 3)
    monkeypatch.setattr(limits, "TRUSTED_PROXY_HOPS", 1)
    make_user(email="alvo@test.com")
    make_user(email="outro@test.com")
    for i in range(3):
        r = client.post(f"{API}/auth/login", json={"email": "alvo@test.com", "password": "errada123"},
                        headers={"X-Forwarded-For": f"203.0.113.{i}"})
        assert r.status_code == 401
    r = client.post(f"{API}/auth/login", json={"email": "ALVO@test.com", "password": "senha1234"},
                    headers={"X-Forwarded-For": "198.51.100.7"})
    assert r.status_code == 429  # nem a senha certa passa durante o bloqueio; maiúsculas não contornam
    assert client.post(f"{API}/auth/login", json={"email": "outro@test.com", "password": "senha1234"}).status_code == 200


def test_rate_limit_reconnects_to_redis_after_failure(monkeypatch):
    import redis

    s = get_settings()
    monkeypatch.setattr(s, "ENV", "development")
    monkeypatch.setattr(ratelimit, "_redis", None)
    clock = {"t": 1000.0}
    monkeypatch.setattr(ratelimit.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(ratelimit, "_redis_failed_at", 0.0)
    calls = []

    class Fake:
        def ping(self):
            calls.append("ping")
            if len(calls) == 1:
                raise redis.ConnectionError("fora do ar")

    monkeypatch.setattr(redis.Redis, "from_url", classmethod(lambda cls, *a, **k: Fake()))
    assert ratelimit._client() is None  # falhou: usa memória
    assert ratelimit._client() is None and len(calls) == 1  # dentro da espera não tenta de novo
    clock["t"] += ratelimit.REDIS_RETRY_SECONDS
    assert isinstance(ratelimit._client(), Fake)  # passou a espera: reconecta
    monkeypatch.setattr(ratelimit, "_redis", None)


# ---------------------------------------------------------------- S4 enumeração / limite de cadastro
def test_register_duplicate_message_does_not_confirm_account(client):
    make_user(email="ja@test.com")
    r = client.post(f"{API}/auth/register", json={"email": "ja@test.com", **REG})
    assert r.status_code == 409 and "cadastrado" not in r.json()["detail"] and "recupere a senha" in r.json()["detail"]


def test_register_limited_per_ip_per_hour(client, limits, monkeypatch):
    from app.api import auth

    monkeypatch.setattr(auth, "REGISTER_PER_IP_HOUR", 2)
    for i in range(2):
        assert client.post(f"{API}/auth/register", json={"email": f"lote{i}@test.com", **REG}).status_code == 201
        client.cookies.clear()
    assert client.post(f"{API}/auth/register", json={"email": "lote9@test.com", **REG}).status_code == 429


# ---------------------------------------------------------------- S7 limite do bcrypt / S11 troca de senha
def test_password_over_72_bytes_rejected_everywhere(client):
    long_pw = "a1" * 36 + "b"  # 73 bytes
    assert client.post(f"{API}/auth/register", json={"email": "longa@test.com", **{**REG, "password": long_pw}}).status_code == 422
    assert client.post(f"{API}/auth/register", json={"email": "acento@test.com", **{**REG, "password": "çã1" * 15}}).status_code == 422
    _, h = make_user(email="troca@test.com")
    r = client.post(f"{API}/users/me/password", json={"current_password": "senha1234", "new_password": long_pw}, headers=h)
    assert r.status_code == 422
    assert client.post(f"{API}/auth/password/reset", json={"token": "x" * 20, "new_password": long_pw}).status_code == 422


def test_change_password_rate_limited_per_user(client, limits):
    _, h = make_user(email="chute@test.com")
    codes = [client.post(f"{API}/users/me/password", json={"current_password": "errada999", "new_password": "nova12345"},
                         headers=h).status_code for _ in range(6)]
    assert codes[:5] == [400] * 5 and codes[5] == 429


# ---------------------------------------------------------------- S9 comunidade
def test_avatar_url_must_be_https(client):
    _, h = make_user()
    for bad in ("javascript:alert(1)", "http://x.com/a.png", "https://x.com/a b.png", "data:image/png;base64,AA"):
        assert client.patch(f"{API}/users/me", json={"avatar_url": bad}, headers=h).status_code == 422, bad
    r = client.patch(f"{API}/users/me", json={"avatar_url": "https://cdn.example.com/a.png"}, headers=h)
    assert r.status_code == 200 and r.json()["profile"]["avatar_url"] == "https://cdn.example.com/a.png"


def test_author_cannot_delete_post_removed_by_moderation(client, admin):
    ua, ha = make_user()
    post = _publish(client, ua, ha)
    _, ah = admin
    assert client.delete(f"{API}/community/posts/{post['id']}", headers=ah).status_code == 204  # moderação
    assert client.delete(f"{API}/community/posts/{post['id']}", headers=ha).status_code == 409
    with SessionLocal() as db:
        assert db.get(CommunityPost, uuid.UUID(post["id"])).status == "removed"  # evidência preservada


def test_author_can_still_delete_own_active_post(client):
    ua, ha = make_user()
    post = _publish(client, ua, ha)
    assert client.delete(f"{API}/community/posts/{post['id']}", headers=ha).status_code == 204
    with SessionLocal() as db:
        assert db.get(CommunityPost, uuid.UUID(post["id"])) is None


def test_blocked_author_post_hidden_by_direct_link(client, admin):
    ua, ha = make_user()
    _, hb = make_user()
    post = _publish(client, ua, ha)
    assert client.get(f"{API}/community/posts/{post['id']}", headers=hb).status_code == 200
    with SessionLocal() as db:
        db.get(User, ua.id).is_blocked = True
        db.commit()
    assert client.get(f"{API}/community/posts/{post['id']}", headers=hb).status_code == 404
    _, ah = admin
    assert client.get(f"{API}/community/posts/{post['id']}", headers=ah).status_code == 200  # admin segue vendo


# ---------------------------------------------------------------- S10 pré-visualização de links (DNS rebinding)
def _addr(ip):
    fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
    return [(fam, socket.SOCK_STREAM, 6, "", (ip, 0))]


def test_link_preview_rejects_private_and_mixed_addresses(monkeypatch):
    for ips in (["127.0.0.1"], ["10.0.0.5"], ["169.254.169.254"], ["::1"], ["93.184.216.34", "192.168.0.1"]):
        monkeypatch.setattr(chat.socket, "getaddrinfo", lambda host, port, ips=ips: sum((_addr(i) for i in ips), []))
        assert chat._public_ip("exemplo.com") is None, ips
    monkeypatch.setattr(chat.socket, "getaddrinfo", lambda host, port: _addr("93.184.216.34"))
    assert chat._public_ip("exemplo.com") == "93.184.216.34"


def test_link_preview_connects_to_validated_ip_not_a_second_dns_lookup(monkeypatch):
    lookups, seen = [], []
    answers = iter(["93.184.216.34", "127.0.0.1"])  # 2ª resolução (rebinding) apontaria para localhost

    def fake_dns(host, port):
        lookups.append(host)
        return _addr(next(answers))

    def handler(request: httpx.Request):
        seen.append((request.url.host, request.headers["host"], request.extensions.get("sni_hostname")))
        return httpx.Response(200, headers={"content-type": "text/html"},
                              text='<html><head><meta property="og:title" content="Título"></head></html>')

    real_client = httpx.Client
    monkeypatch.setattr(chat.socket, "getaddrinfo", fake_dns)
    monkeypatch.setattr(chat.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    out = chat.fetch_preview("https://exemplo.com/artigo?x=1")
    assert out and out["title"] == "Título"
    assert lookups == ["exemplo.com"]  # uma única resolução, usada na conexão
    assert seen == [("93.184.216.34", "exemplo.com", "exemplo.com")]


def test_link_preview_validates_each_redirect_hop(monkeypatch):
    monkeypatch.setattr(chat.socket, "getaddrinfo",
                        lambda host, port: _addr("93.184.216.34" if host == "exemplo.com" else "10.0.0.1"))

    def handler(request: httpx.Request):
        return httpx.Response(302, headers={"location": "http://interno.local/admin"})

    real_client = httpx.Client
    monkeypatch.setattr(chat.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    assert chat.fetch_preview("https://exemplo.com/") is None
