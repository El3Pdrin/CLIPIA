import os
import tempfile
import uuid

_tmp = tempfile.mkdtemp(prefix="clipia-tests-")
# Opcional (FASE 2): TEST_DATABASE_URL=postgresql+psycopg://...@127.0.0.1:porta/banco roda a suíte num PostgreSQL local.
# O banco é APAGADO e recriado a cada teste: só endereços locais são aceitos (nunca um banco compartilhado ou de produção).
_test_db = os.environ.get("TEST_DATABASE_URL", "").strip()
if _test_db:
    from urllib.parse import urlsplit

    if not _test_db.startswith("postgresql") or urlsplit(_test_db).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise RuntimeError("TEST_DATABASE_URL deve ser um PostgreSQL local (127.0.0.1/localhost)")
os.environ.update({
    "ENV": "test",
    "DATABASE_URL": _test_db or f"sqlite:///{_tmp}/test.db",
    "CELERY_TASK_ALWAYS_EAGER": "true",
    "FFMPEG_DISABLED": "true",
    "AI_PROVIDER_MODE": "mock",
    "PAYMENT_PROVIDER": "mock",
    "MERCADOPAGO_WEBHOOK_SECRET": "test-webhook-secret",
    "RATE_LIMIT_ENABLED": "false",
    "CHAT_LINK_PREVIEW_ENABLED": "false",
    "STORAGE_LOCAL_DIR": f"{_tmp}/storage",
    "WORK_DIR": f"{_tmp}/work",
    "SECRET_KEY": "test-secret-key-with-enough-length-123456",
    # Asaas: só valores falsos de Sandbox; .env/.env.local são ignorados quando ENV=test (config.get_settings).
    "ASAAS_API_KEY": "$aact_hmlg_chave_falsa_de_teste",
    "ASAAS_API_URL": "https://api-sandbox.asaas.com/v3",
    "ASAAS_ENV": "sandbox",
    "ASAAS_ALLOW_PRODUCTION": "false",
    "ASAAS_WEBHOOK_TOKEN": "token-falso-de-webhook-somente-para-testes-0001",
    "MERCADOPAGO_ACCESS_TOKEN": "",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User, UserProfile  # noqa: E402
from app.services import credits  # noqa: E402


def _block_network():
    """Bloqueio central de rede externa: nenhum teste alcança APIs reais (Asaas, Mercado Pago, IA...).
    Só a API simulada (httpx.MockTransport) e conexões locais (127.0.0.1/::1) passam."""
    import socket

    import httpx

    def denied(*_a, **_k):
        raise RuntimeError("Acesso à rede externa bloqueado nos testes: use httpx.MockTransport")

    httpx.HTTPTransport.handle_request = denied
    httpx.AsyncHTTPTransport.handle_async_request = denied
    connect, connect_ex = socket.socket.connect, socket.socket.connect_ex
    local = {"127.0.0.1", "::1", "localhost"}

    def is_local(sock, address):
        return sock.family == getattr(socket, "AF_UNIX", None) or (isinstance(address, tuple) and address[0] in local)

    def guarded(sock, address):
        if not is_local(sock, address):
            denied()
        return connect(sock, address)

    def guarded_ex(sock, address):
        if not is_local(sock, address):
            denied()
        return connect_ex(sock, address)

    socket.socket.connect, socket.socket.connect_ex = guarded, guarded_ex


_block_network()


@pytest.fixture(autouse=True)
def _db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


def make_user(role: str = "user", balance: int = 0, email: str | None = None, subscriber: bool = False) -> tuple[User, dict]:
    s = SessionLocal()
    u = User(email=email or f"{uuid.uuid4().hex[:8]}@test.com", password_hash=hash_password("senha1234"), role=role)
    u.profile = UserProfile(name="Teste")
    s.add(u)
    s.flush()
    credits.ensure_wallet(s, u.id)
    if balance:
        credits.add_credits(s, user_id=u.id, amount=balance, key=f"seed:{u.id}", type_="admin_adjust", description="seed")
    if subscriber:  # assinatura ativa (necessária para comprar pacotes adicionais)
        from datetime import timedelta

        from app.models import Subscription, utcnow

        s.add(Subscription(user_id=u.id, plan_id="creator", status="active", provider="mock", monthly_credits=120,
                           amount_cents=2990, current_period_end=utcnow() + timedelta(days=30), started_at=utcnow(),
                           is_test=True))
    s.commit()
    token = create_access_token(str(u.id), u.role, u.token_version)
    s.close()
    return u, {"Authorization": f"Bearer {token}"}


@pytest.fixture
def user():
    return make_user(balance=100)


@pytest.fixture
def admin():
    return make_user(role="admin")


@pytest.fixture(autouse=True)
def _fresh_pricing_cache():
    from app.services import pricing

    pricing.invalidate()
    yield
    pricing.invalidate()
