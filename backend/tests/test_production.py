import io
from datetime import timedelta

from PIL import Image

from app.core.config import Settings, get_settings
from app.core.db import SessionLocal
from app.models import ChatMessageAttachment, Subscription, utcnow
from app.services import maintenance, pricing
from tests.conftest import make_user

API = "/api/v1"


def test_production_config_validation():
    bad = Settings(ENV="production", _env_file=None, SECRET_KEY="dev-only-x", DATABASE_URL="sqlite:///x.db",
                   COOKIE_SECURE=False, API_PUBLIC_URL="http://x", CELERY_TASK_ALWAYS_EAGER=False, RATE_LIMIT_ENABLED=True)
    errs = " ".join(bad.production_errors())
    for k in ("SECRET_KEY", "PostgreSQL", "COOKIE_SECURE", "https://"):
        assert k in errs
    assert not bad.docs_enabled
    good = Settings(ENV="production", _env_file=None, SECRET_KEY="x" * 48, DATABASE_URL="postgresql+psycopg://u:p@db/app",
                    COOKIE_SECURE=True, CORS_ORIGINS="https://app.clipia.com.br", API_PUBLIC_URL="https://api.clipia.com.br",
                    FRONTEND_URL="https://app.clipia.com.br", PAYMENT_PROVIDER="mercadopago", AI_PROVIDER_MODE="live",
                    STORAGE_PROVIDER="r2", R2_ACCOUNT_ID="acc", R2_ACCESS_KEY_ID="ak", R2_SECRET_ACCESS_KEY="sk", R2_BUCKET="bkt", MEDIA_IMPORT_PROVIDER="ytdlp", GOOGLE_CLIENT_ID="cid", GOOGLE_CLIENT_SECRET="gs", TOKEN_ENCRYPTION_KEY="k", YOUTUBE_API_KEY="yk", SMTP_HOST="smtp.x.com", SMTP_FROM="a@x.com", CELERY_TASK_ALWAYS_EAGER=False, RATE_LIMIT_ENABLED=True)
    assert good.production_errors() == [] and good.production_warnings() == []
    assert Settings(ENV="development", _env_file=None).production_errors() == []
    assert good.model_copy(update={"CELERY_TASK_ALWAYS_EAGER": False, "RATE_LIMIT_ENABLED": True}).production_errors() == []


def test_request_id_headers_and_readiness(client):
    r = client.get(f"{API}/health", headers={"X-Request-ID": "abc12345-req"})
    assert r.headers["X-Request-ID"] == "abc12345-req"
    assert r.headers["X-Content-Type-Options"] == "nosniff" and "default-src 'none'" in r.headers["Content-Security-Policy"]
    assert len(client.get(f"{API}/health", headers={"X-Request-ID": "<script>"}).headers["X-Request-ID"]) == 32
    ready = client.get(f"{API}/health/ready")
    assert ready.status_code == 200 and ready.json()["checks"]["database"] == "ok"


def test_unhandled_error_is_generic_with_request_id(client, monkeypatch):
    monkeypatch.setattr(pricing, "packages", lambda: (_ for _ in ()).throw(RuntimeError("segredo interno")))
    r = client.get(f"{API}/credits/packages")
    assert r.status_code == 500 and "segredo" not in r.text and r.json()["request_id"] == r.headers["X-Request-ID"]


def test_forwarded_for_only_trusted_behind_proxy(client, monkeypatch):
    from starlette.requests import Request

    from app.core.ratelimit import client_ip

    def req(xff):
        return Request({"type": "http", "headers": [(b"x-forwarded-for", xff.encode())], "client": ("10.0.0.2", 1)})

    assert client_ip(req("1.2.3.4")) == "10.0.0.2"  # sem proxy confiável: cabeçalho ignorado
    monkeypatch.setattr(get_settings(), "TRUSTED_PROXY_HOPS", 1)
    assert client_ip(req("6.6.6.6, 203.0.113.9")) == "203.0.113.9"  # cliente não consegue forjar a entrada do proxy


def test_mock_providers_blocked_in_production(client, monkeypatch):
    _, h = make_user(balance=100, subscriber=True)
    monkeypatch.setattr(get_settings(), "ENV", "production")
    r = client.post(f"{API}/payments/checkout", json={"package_id": pricing.packages()[0]["id"], "method": "pix"}, headers=h)
    assert r.status_code == 503 and "gateway" in r.json()["detail"]
    plan = pricing.plans()[0]["id"]
    assert client.post(f"{API}/subscriptions", json={"plan_id": plan}, headers=h).status_code >= 400
    assert client.post(f"{API}/subscriptions/mock-charge", headers=h).status_code == 404
    p = client.post(f"{API}/projects", json={"type": "stories", "title": "Teste"}, headers=h).json()
    g = client.post(f"{API}/stories/projects/{p['id']}/script",
                    json={"prompt": "Um gato astronauta explora Marte", "duration_seconds": 30}, headers=h)
    assert g.status_code == 503 and "provedores de IA" in g.json()["detail"], g.text
    w = client.get(f"{API}/credits/wallet", headers=h).json()
    assert (w["balance"], w["reserved"]) == (100, 0)


def test_cleanup_orphan_attachments(client):
    u, h = make_user()
    room = next(r for r in client.get(f"{API}/chat/rooms", headers=h).json() if r["slug"] == "geral")
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "purple").save(buf, "PNG")
    att = client.post(f"{API}/chat/rooms/{room['id']}/attachments", files={"file": ("a.png", buf.getvalue(), "image/png")},
                      headers=h).json()
    assert maintenance.cleanup_orphan_attachments() == 0  # recente: preservado
    s = SessionLocal()
    s.get(ChatMessageAttachment, __import__("uuid").UUID(att["id"])).created_at = utcnow() - timedelta(hours=25)
    s.commit()
    s.close()
    assert maintenance.cleanup_orphan_attachments() == 1
    assert maintenance.cleanup_orphan_attachments() == 0


def test_expire_subscriptions_sweep(client):
    _, h = make_user()
    client.post(f"{API}/subscriptions", json={"plan_id": pricing.plans()[0]["id"]}, headers=h)
    client.post(f"{API}/subscriptions/mock-charge", headers=h)
    sid = client.post(f"{API}/subscriptions/cancel", headers=h).json()["subscription"]["id"]
    s = SessionLocal()
    s.get(Subscription, __import__("uuid").UUID(sid)).current_period_end = utcnow() - timedelta(minutes=5)
    s.commit()
    s.close()
    assert maintenance.expire_subscriptions() == 1
    s = SessionLocal()
    assert s.get(Subscription, __import__("uuid").UUID(sid)).status == "canceled"
    s.close()


def test_public_deploy_requires_production_env_and_real_payments():
    assert Settings(ENV="development", _env_file=None).environment_errors() == []
    errs = Settings(ENV="development", _env_file=None, API_PUBLIC_URL="https://api.clipia.com.br").environment_errors()
    assert errs and "ENV=production" in errs[0]
    assert Settings(ENV="production", _env_file=None, API_PUBLIC_URL="https://api.clipia.com.br").environment_errors() == []
    prod = Settings(ENV="production", _env_file=None, PAYMENT_PROVIDER="mock")
    assert any("PAYMENT_PROVIDER=mock" in e for e in prod.production_errors())
