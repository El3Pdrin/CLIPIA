import os
import tempfile
import uuid

_tmp = tempfile.mkdtemp(prefix="clipia-tests-")
os.environ.update({
    "ENV": "test",
    "DATABASE_URL": f"sqlite:///{_tmp}/test.db",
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
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.core.security import create_access_token, hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User, UserProfile  # noqa: E402
from app.services import credits  # noqa: E402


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
