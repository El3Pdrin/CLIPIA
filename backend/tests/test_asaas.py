"""Integração Asaas com a API simulada (httpx.MockTransport): nenhuma chamada real, nenhuma chave exposta."""
import json
import uuid

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings, get_settings
from app.core.errors import ProviderError
from app.core.db import SessionLocal
from app.models import BillingCustomer, Payment, Subscription, WebhookEvent
from app.providers import registry
from app.providers.asaas import AsaasProvider, normalize_status
from app.services.payments import valid_document
from tests.conftest import make_user

API = "/api/v1"
TOKEN = "w" * 40
CPF = "529.982.247-25"  # CPF válido de exemplo (dígitos verificadores corretos)


class FakeAsaas:
    def __init__(self):
        self.customers, self.payments, self.subs, self.calls = {}, {}, {}, []
        self.n = 0
        self.down = False      # simula Asaas indisponível (HTTP 500)
        self.hidden = set()    # cobranças que a API responde como 404 (ainda não consultáveis)
        self.lose = set()      # POST ("/payments" ou "/subscriptions") que cria o recurso e perde a resposta (timeout)
        self.list_down = False # buscas por externalReference indisponíveis (HTTP 500)
        self.qr_down = False   # QR Code do Pix ainda indisponível (HTTP 404) depois da cobrança criada
        self.invoice_down = False  # faturas da assinatura indisponíveis (HTTP 500) depois da assinatura criada
        self.unlisted = set()  # assinaturas ainda invisíveis na busca por externalReference (atraso do gateway)
        self.sticky = set()    # assinaturas cujo DELETE responde 200 mas não surte efeito
        self.refund_fail = False  # estorno recusado (HTTP 400, ex.: saldo insuficiente)

    def _id(self, prefix):
        self.n += 1
        return f"{prefix}_{self.n:06d}"

    def handler(self, req: httpx.Request) -> httpx.Response:
        assert req.headers["access_token"] and req.headers["user-agent"]
        path, method = req.url.path.removeprefix("/v3"), req.method
        body = json.loads(req.content) if req.content else {}
        self.calls.append((method, path, body))
        if self.down:
            return httpx.Response(500, json={"errors": [{"code": "internal_error"}]})
        if path == "/customers" and method == "GET":
            ref = req.url.params.get("externalReference")
            return httpx.Response(200, json={"data": [c for c in self.customers.values() if c["externalReference"] == ref]})
        if path == "/customers" and method == "POST":
            assert body["cpfCnpj"].isdigit()
            c = {"id": self._id("cus"), **body}
            self.customers[c["id"]] = c
            return httpx.Response(200, json=c)
        if path in ("/payments", "/subscriptions") and method == "GET":
            if self.list_down:
                return httpx.Response(500, json={"errors": [{"code": "internal_error"}]})
            ref, items = req.url.params.get("externalReference"), self.payments if path == "/payments" else self.subs
            st = req.url.params.get("status")
            return httpx.Response(200, json={"data": [x for x in items.values() if x.get("externalReference") == ref
                                                      and not x.get("deleted") and (not st or x.get("status") == st)
                                                      and x.get("id") not in self.unlisted]})
        if path == "/payments" and method == "POST":
            p = {"id": self._id("pay"), "status": "PENDING", "invoiceUrl": "https://sandbox.asaas.com/i/x",
                 "bankSlipUrl": "https://sandbox.asaas.com/b/x" if body["billingType"] == "BOLETO" else None, **body}
            self.payments[p["id"]] = p
            if path in self.lose:
                self.lose.discard(path)
                raise httpx.ReadTimeout("resposta perdida", request=req)
            return httpx.Response(200, json=p)
        if path.startswith("/payments/") and path.endswith("/pixQrCode"):
            if self.qr_down:
                return httpx.Response(404, json={"errors": [{"code": "not_found"}]})
            return httpx.Response(200, json={"payload": "00020126-PIX", "encodedImage": "aW1n", "expirationDate": "2027-01-01"})
        if path.startswith("/payments/") and path.endswith("/refund") and method == "POST":
            if self.refund_fail:
                return httpx.Response(400, json={"errors": [{"code": "invalid_action", "description": "Saldo insuficiente"}]})
            p = self.payments[path.split("/")[2]]
            p["status"] = "REFUND_REQUESTED"  # o desfecho (REFUNDED) chega depois, pelo webhook
            return httpx.Response(200, json=p)
        if path.startswith("/payments/") and method == "DELETE":
            p = self.payments[path.split("/")[2]]
            ok = p.get("status") == "PENDING"
            if ok:
                p["deleted"] = True
            return httpx.Response(200 if ok else 400, json={"deleted": ok, "id": p["id"]} if ok
                                  else {"errors": [{"code": "invalid_action"}]})
        if path.startswith("/payments/") and method == "GET":
            p = None if path.split("/")[2] in self.hidden else self.payments.get(path.split("/")[2])
            return httpx.Response(200, json=p) if p else httpx.Response(404, json={"errors": [{"code": "not_found"}]})
        if path.startswith("/sandbox/payment/") and path.endswith("/confirm"):
            pid = path.split("/")[3]
            self.payments[pid]["status"] = "CONFIRMED"
            return httpx.Response(200, json=self.payments[pid])
        if path == "/subscriptions" and method == "POST":
            s = {"id": self._id("sub"), "status": "ACTIVE", "dateCreated": __import__("datetime").date.today().isoformat(), **body}
            self.subs[s["id"]] = s
            self.add_sub_payment(s["id"])
            if path in self.lose:
                self.lose.discard(path)
                raise httpx.ReadTimeout("resposta perdida", request=req)
            return httpx.Response(200, json=s)
        if path.startswith("/subscriptions/") and path.endswith("/payments"):
            if self.invoice_down:
                return httpx.Response(500, json={"errors": [{"code": "internal_error"}]})
            sid = path.split("/")[2]
            return httpx.Response(200, json={"data": [p for p in self.payments.values() if p.get("subscription") == sid]})
        if path.startswith("/subscriptions/") and method == "PUT":
            self.subs[path.split("/")[2]].update(body)
            return httpx.Response(200, json=self.subs[path.split("/")[2]])
        if path.startswith("/subscriptions/") and method == "DELETE":
            if path.split("/")[2] not in self.sticky:
                self.subs[path.split("/")[2]]["deleted"] = True
            return httpx.Response(200, json={"deleted": True, "id": path.split("/")[2]})
        if path.startswith("/subscriptions/") and method == "GET":
            return httpx.Response(200, json=self.subs[path.split("/")[2]])
        return httpx.Response(404, json={"errors": [{"code": "unexpected"}]})

    def add_sub_payment(self, sid: str, value=None) -> str:
        s = self.subs[sid]
        p = {"id": self._id("pay"), "status": "PENDING", "subscription": sid, "value": value or s["value"], "invoiceUrl": "https://sandbox.asaas.com/i/s"}
        self.payments[p["id"]] = p
        return p["id"]


@pytest.fixture
def asaas(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "PAYMENT_PROVIDER", "asaas")
    monkeypatch.setattr(s, "ASAAS_ENV", "sandbox")
    monkeypatch.setattr(s, "ASAAS_API_URL", "https://api-sandbox.asaas.com/v3")
    monkeypatch.setattr(s, "ASAAS_API_KEY", SecretStr("$aact_hmlg_teste_local"))
    monkeypatch.setattr(s, "ASAAS_WEBHOOK_TOKEN", SecretStr(TOKEN))
    fake = FakeAsaas()
    monkeypatch.setattr(AsaasProvider, "transport", httpx.MockTransport(fake.handler))
    registry.get_payment.cache_clear()
    yield fake
    registry.get_payment.cache_clear()


def _wh(client, event, payment_id=None, event_id=None, token=TOKEN, sub_id=None):
    body = {"id": event_id or f"evt_{uuid.uuid4().hex}", "event": event}
    if payment_id:
        body["payment"] = {"id": payment_id, "status": "RECEIVED"}  # payload nunca é usado como fonte do status
    if sub_id:
        body["subscription"] = {"id": sub_id}
    return client.post(f"{API}/payments/webhook/asaas", json=body, headers={"asaas-access-token": token})


def _balance(client, h):
    return client.get(f"{API}/credits/wallet", headers=h).json()["balance"]


def test_status_mapping_and_document_validation():
    assert normalize_status("RECEIVED") == normalize_status("CONFIRMED") == "approved"
    assert normalize_status("PENDING") == "pending" and normalize_status("OVERDUE") == "rejected"
    assert normalize_status("REFUNDED") == normalize_status("CHARGEBACK_REQUESTED") == "refunded"
    assert normalize_status("REFUND_REQUESTED") == normalize_status("AWAITING_CHARGEBACK_REVERSAL") == "refund_pending"
    assert normalize_status("PENDING", deleted=True) == "rejected"
    assert valid_document(CPF) == "52998224725" and valid_document("111.111.111-11") is None
    assert valid_document("11.222.333/0001-81") == "11222333000181" and valid_document("123") is None


def test_config_guards(monkeypatch, asaas):
    s = get_settings()
    assert s.asaas_errors() == []
    monkeypatch.setattr(s, "ASAAS_API_URL", "https://api.asaas.com/v3")
    assert any("ASAAS_API_URL" in e for e in s.asaas_errors())
    monkeypatch.setattr(s, "ASAAS_API_URL", "https://api-sandbox.asaas.com/v3")
    monkeypatch.setattr(s, "ASAAS_WEBHOOK_TOKEN", SecretStr("curto"))
    assert any("WEBHOOK_TOKEN" in e for e in s.asaas_errors())
    monkeypatch.setattr(s, "ASAAS_ENV", "production")
    monkeypatch.setattr(s, "ASAAS_WEBHOOK_TOKEN", SecretStr(TOKEN))
    assert any("reais" in e for e in s.asaas_errors())  # pagamentos reais bloqueados sem liberação explícita


def test_addon_pix_checkout_customer_once_and_webhook_credits_once(client, asaas):
    u, h = make_user(subscriber=True)
    body = {"package_id": "pequeno", "method": "pix"}
    r = client.post(f"{API}/payments/checkout", json=body, headers={**h, "Idempotency-Key": "a1"})
    assert r.status_code == 422 and "CPF" in r.json()["detail"]
    r = client.post(f"{API}/payments/checkout", json={**body, "cpf_cnpj": "111.111.111-11"}, headers={**h, "Idempotency-Key": "a2"})
    assert r.status_code == 422
    assert client.get(f"{API}/payments/billing-profile", headers=h).json()["document_required"] is True
    p = client.post(f"{API}/payments/checkout", json={**body, "cpf_cnpj": CPF}, headers={**h, "Idempotency-Key": "a3"}).json()
    assert p["provider"] == "asaas" and p["is_test"] and p["pix_qr_code"] == "00020126-PIX" and p["status"] == "pending"
    prof = client.get(f"{API}/payments/billing-profile", headers=h).json()
    assert prof["document_required"] is False and prof["document_last4"] == "4725" and "boleto" in prof["methods"]
    assert "52998224725" not in json.dumps(prof)
    created = [c for c in asaas.calls if c[:2] == ("POST", "/payments")][0][2]
    assert created["billingType"] == "PIX" and created["value"] == 24.9 and created["externalReference"] == p["id"]
    # segunda compra: reaproveita o cliente (sem novo CPF, sem novo cadastro)
    p2 = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "boleto"}, headers={**h, "Idempotency-Key": "a4"}).json()
    assert p2["bank_slip_url"] and sum(1 for c in asaas.calls if c[:2] == ("POST", "/customers")) == 1
    with SessionLocal() as db:
        assert db.query(BillingCustomer).filter_by(user_id=u.id).count() == 1

    pid = db_pid(p["id"])
    assert _balance(client, h) == 0
    assert _wh(client, "PAYMENT_RECEIVED", pid, token="errado" * 8).status_code == 401
    assert _wh(client, "PAYMENT_RECEIVED", pid).json()["status"] == "processed"  # API ainda diz PENDING
    assert _balance(client, h) == 0  # sem confirmação válida na API, nenhum crédito
    asaas.payments[pid]["status"] = "RECEIVED"
    assert _wh(client, "PAYMENT_RECEIVED", pid, event_id="evt_1").json()["status"] == "processed"
    assert _wh(client, "PAYMENT_RECEIVED", pid, event_id="evt_1").json()["status"] == "duplicate"
    assert _wh(client, "PAYMENT_CONFIRMED", pid, event_id="evt_2").json()["status"] == "processed"
    assert _balance(client, h) == 100
    asaas.payments[pid]["status"] = "REFUNDED"
    _wh(client, "PAYMENT_REFUNDED", pid, event_id="evt_3")
    assert _balance(client, h) == 0
    with SessionLocal() as db:
        assert db.query(WebhookEvent).filter_by(provider="asaas").count() == 4


def db_pid(payment_id: str) -> str:
    with SessionLocal() as db:
        return db.get(Payment, uuid.UUID(payment_id)).provider_payment_id


def test_sandbox_confirm_reads_status_back_from_api(client, asaas):
    _, h = make_user(subscriber=True)
    p = client.post(f"{API}/payments/checkout", json={"package_id": "medio", "method": "card", "cpf_cnpj": CPF}, headers=h).json()
    assert p["checkout_url"].startswith("https://sandbox.asaas.com")
    r = client.post(f"{API}/payments/{p['id']}/mock-approve", headers=h).json()
    assert r["status"] == "approved" and ("POST", f"/sandbox/payment/{db_pid(p['id'])}/confirm", {}) in asaas.calls
    assert _balance(client, h) == 250


def test_monthly_and_annual_subscriptions_change_and_cancel(client, asaas):
    _, h = make_user()
    s = client.post(f"{API}/subscriptions", json={"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF},
                    headers=h).json()["subscription"]
    assert s["status"] == "pending" and s["checkout_url"]
    sent = [c for c in asaas.calls if c[:2] == ("POST", "/subscriptions")][0][2]
    assert sent["cycle"] == "MONTHLY" and sent["value"] == 29.9 and sent["billingType"] == "PIX"
    sid = list(asaas.subs)[0]
    first = [k for k, v in asaas.payments.items() if v.get("subscription") == sid][0]
    _wh(client, "PAYMENT_CREATED", first)
    assert client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]["status"] == "pending"
    asaas.payments[first]["status"] = "RECEIVED"
    _wh(client, "PAYMENT_RECEIVED", first)
    s = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]
    assert s["status"] == "active" and _balance(client, h) == 120
    # renovação: nova cobrança paga → créditos acumulam
    nxt = asaas.add_sub_payment(sid)
    asaas.payments[nxt]["status"] = "CONFIRMED"
    _wh(client, "PAYMENT_CONFIRMED", nxt)
    _wh(client, "PAYMENT_CONFIRMED", nxt)  # outro evento do mesmo pagamento: sem crédito duplicado
    assert _balance(client, h) == 240
    # upgrade: cobrança avulsa da diferença proporcional; o plano só muda após a confirmação no Asaas
    assert client.post(f"{API}/subscriptions/change-plan", json={"plan_id": "pro"}, headers=h).json()["code"] == "upgrade_required"
    q = client.get(f"{API}/subscriptions/upgrade-quote?plan_id=pro", headers=h).json()
    r = client.post(f"{API}/subscriptions/upgrade", json={"plan_id": "pro", "method": "pix"}, headers=h)
    assert r.status_code == 201 and r.json()["subscription"]["plan_id"] == "creator"
    assert r.json()["subscription"]["pending_upgrade"]["amount_cents"] == q["amount_cents"]
    upid = [k for k, v in asaas.payments.items() if not v.get("subscription")][-1]
    assert asaas.payments[upid]["value"] == q["amount_cents"] / 100 and not [c for c in asaas.calls if c[0] == "PUT"]
    _wh(client, "PAYMENT_CREATED", upid)
    assert client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]["plan_id"] == "creator"
    asaas.payments[upid]["status"] = "RECEIVED"
    _wh(client, "PAYMENT_RECEIVED", upid)
    _wh(client, "PAYMENT_CONFIRMED", upid)  # repetição: aplicado uma única vez
    s = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]
    assert s["plan_id"] == "pro" and s["amount_cents"] == 5990 and _balance(client, h) == 240 + q["credits_now"]
    put = [c for c in asaas.calls if c[0] == "PUT"][-1][2]
    assert put["value"] == 59.9 and put["updatePendingPayments"] is True
    up = asaas.add_sub_payment(sid, value=59.9)
    asaas.payments[up]["status"] = "RECEIVED"
    _wh(client, "PAYMENT_RECEIVED", up)
    assert _balance(client, h) == 540 + q["credits_now"]
    # cancelamento: DELETE no Asaas; créditos preservados; evento do Asaas é idempotente
    c = client.post(f"{API}/subscriptions/cancel", headers=h).json()["subscription"]
    assert c["cancel_at_period_end"] and asaas.subs[sid].get("deleted")
    assert _wh(client, "SUBSCRIPTION_DELETED", sub_id=sid).json()["status"] == "processed"
    assert _balance(client, h) == 540 + q["credits_now"]

    _, h2 = make_user()
    a = client.post(f"{API}/subscriptions", json={"plan_id": "pro", "billing_cycle": "annual", "method": "card", "cpf_cnpj": CPF},
                    headers=h2).json()["subscription"]
    sent = [c for c in asaas.calls if c[:2] == ("POST", "/subscriptions")][-1][2]
    assert sent["cycle"] == "YEARLY" and sent["value"] == 610.98 and sent["billingType"] == "CREDIT_CARD"
    r = client.post(f"{API}/subscriptions/mock-charge", headers=h2).json()["subscription"]  # simulação do Sandbox
    assert r["status"] == "active" and r["billing_cycle"] == "annual" and a["amount_cents"] == 61098
    assert _balance(client, h2) == 300  # anual: créditos liberados mês a mês


def test_historical_mercadopago_payment_is_read_only(client, asaas):
    u, h = make_user()
    with SessionLocal() as db:
        p = Payment(user_id=u.id, provider="mercadopago", provider_payment_id="123", method="pix", package_id="x", credits=10,
                    amount_cents=500, status="pending", idempotency_key="mp-old", events=[])
        db.add(p)
        db.commit()
        pid = p.id
    r = client.get(f"{API}/payments/{pid}", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "pending" and r.json()["provider"] == "mercadopago"
    assert not any("/payments/123" in c[1] for c in asaas.calls)


def test_sandbox_never_accepts_payments_in_production(client, asaas, monkeypatch):
    _, h = make_user(subscriber=True)
    monkeypatch.setattr(get_settings(), "ENV", "production")
    r = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF}, headers=h)
    assert r.status_code == 503 and not asaas.calls
    with SessionLocal() as db:
        assert db.query(Subscription).count() == 1  # só a assinatura de teste da fixture


def test_isolation_settings_ignore_env_files_and_use_fake_sandbox_key():
    s = get_settings()
    assert s.ENV == "test" and s.ASAAS_ENV == "sandbox" and not s.ASAAS_ALLOW_PRODUCTION
    assert s.ASAAS_API_KEY.get_secret_value().startswith("$aact_hmlg_chave_falsa")
    assert Settings.model_config["env_file"]  # o .env.local existe para dev, mas é ignorado com ENV=test


def test_isolation_real_asaas_api_is_blocked_without_mock(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "PAYMENT_PROVIDER", "asaas")
    monkeypatch.setattr(AsaasProvider, "transport", None)
    with pytest.raises(ProviderError):
        AsaasProvider()._call("GET", "/finance/balance", "x")
    with pytest.raises(RuntimeError):  # mesmo fora do provider, a rede externa está bloqueada
        httpx.get("https://api-sandbox.asaas.com/v3/finance/balance")


def test_isolation_mixed_environments_fail_safe():
    base = dict(_env_file=None, PAYMENT_PROVIDER="asaas", ASAAS_WEBHOOK_TOKEN="w" * 40)
    assert any("produção" in e for e in Settings(**base, ASAAS_API_KEY="$aact_prod_x").asaas_errors())
    assert any("Sandbox" in e for e in Settings(**base, ASAAS_ENV="production", ASAAS_ALLOW_PRODUCTION=True,
               ASAAS_API_URL="https://api.asaas.com/v3", ASAAS_API_KEY="$aact_hmlg_x").asaas_errors())
    assert any("Testes" in e for e in Settings(**base, ENV="test", ASAAS_ENV="production",
               ASAAS_API_KEY="$aact_prod_x").asaas_errors())



# ---------- Correções pós-homologação: classificação do webhook e retorno da troca de plano

def _paid_checkout(client, asaas, h):
    p = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF},
                    headers={**h, "Idempotency-Key": uuid.uuid4().hex}).json()
    return p, db_pid(p["id"])


def _event_row(event_id):
    with SessionLocal() as db:
        row = db.query(WebhookEvent).filter_by(provider="asaas", event_id=event_id).one_or_none()
        return row and row.result


def test_webhook_nonexistent_payment_is_recorded_without_retry_or_credits(client, asaas):
    u, h = make_user(subscriber=True)
    r = _wh(client, "PAYMENT_CONFIRMED", "pay_inexistente", event_id="evt_404")
    assert r.status_code == 200 and r.json()["status"] == "not_found"  # inválido: o Asaas não reenvia
    assert _event_row("evt_404") == "not_found"  # registrado para auditoria, nunca descartado em silêncio
    assert _wh(client, "PAYMENT_CONFIRMED", "pay_inexistente", event_id="evt_404").json()["status"] == "duplicate"
    assert _balance(client, h) == 0


def test_webhook_valid_payment_processed_once(client, asaas):
    _, h = make_user(subscriber=True)
    _, pid = _paid_checkout(client, asaas, h)
    asaas.payments[pid]["status"] = "CONFIRMED"
    assert _wh(client, "PAYMENT_CONFIRMED", pid, event_id="evt_ok").json()["status"] == "processed"
    assert _wh(client, "PAYMENT_CONFIRMED", pid, event_id="evt_ok").json()["status"] == "duplicate"
    assert _wh(client, "PAYMENT_RECEIVED", pid, event_id="evt_ok2").json()["status"] == "processed"
    assert _balance(client, h) == 100  # dois eventos do mesmo pagamento: créditos uma vez


def test_webhook_temporary_asaas_failure_returns_503_then_succeeds_on_retry(client, asaas):
    _, h = make_user(subscriber=True)
    _, pid = _paid_checkout(client, asaas, h)
    asaas.payments[pid]["status"] = "RECEIVED"
    asaas.down = True
    r = _wh(client, "PAYMENT_RECEIVED", pid, event_id="evt_tmp")
    assert r.status_code == 503 and _balance(client, h) == 0
    assert _event_row("evt_tmp") is None  # nada gravado: a nova entrega processa normalmente
    asaas.down = False
    assert _wh(client, "PAYMENT_RECEIVED", pid, event_id="evt_tmp").json()["status"] == "processed"
    assert _balance(client, h) == 100


def test_webhook_known_payment_still_404_retries_then_goes_to_reconciliation(client, asaas):
    from app.services.payments import WEBHOOK_RETRY_LIMIT

    _, h = make_user(subscriber=True)
    _, pid = _paid_checkout(client, asaas, h)
    asaas.payments[pid]["status"] = "RECEIVED"
    asaas.hidden.add(pid)  # cobrança do CLIPIA ainda não consultável
    for i in range(1, WEBHOOK_RETRY_LIMIT):
        assert _wh(client, "PAYMENT_RECEIVED", pid, event_id="evt_late").status_code == 503
        assert _event_row("evt_late") == f"retry:{i}"
    r = _wh(client, "PAYMENT_RECEIVED", pid, event_id="evt_late")
    assert r.status_code == 200 and r.json()["status"] == "needs_reconciliation"  # sem tentativas infinitas
    assert _balance(client, h) == 0  # nunca marcado como pago só porque o webhook chegou
    # disponível de novo: uma nova notificação (outro evento) processa e credita uma única vez
    asaas.hidden.clear()
    assert _wh(client, "PAYMENT_RECEIVED", pid, event_id="evt_late2").json()["status"] == "processed"
    assert _balance(client, h) == 100


def test_webhook_unknown_event_and_foreign_payment_never_grant_credits(client, asaas):
    _, h = make_user(subscriber=True)
    assert _wh(client, "PAYMENT_BANK_SLIP_VIEWED", event_id="evt_unk").json()["status"] == "ignored"
    assert _event_row("evt_unk") == "ignored"
    asaas.payments["pay_alheio"] = {"id": "pay_alheio", "status": "RECEIVED", "value": 999, "externalReference": None}
    assert _wh(client, "PAYMENT_RECEIVED", "pay_alheio", event_id="evt_alheio").json()["status"] == "unknown_payment"
    assert _event_row("evt_alheio") == "unknown_payment"
    assert _balance(client, h) == 0


def test_change_plan_response_shows_current_and_scheduled_plan(client, asaas):
    _, h = make_user()
    client.post(f"{API}/subscriptions", json={"plan_id": "pro", "billing_cycle": "monthly", "method": "boleto", "cpf_cnpj": CPF},
                headers=h)
    client.post(f"{API}/subscriptions/mock-charge", headers=h)
    before = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]
    assert before["pending_plan"] is None and before["next_charge"]["amount_cents"] == 5990
    r = client.post(f"{API}/subscriptions/change-plan", json={"plan_id": "creator"}, headers=h)
    s = r.json()["subscription"]
    assert r.status_code == 200
    # plano atual sem alteração antes da próxima cobrança (downgrade)
    assert (s["plan_id"], s["plan_name"], s["status"], s["monthly_credits"], s["amount_cents"]) == ("pro", "Pro", "active", 300, 5990)
    # plano agendado: nome, créditos, valor aplicável e data prevista (= fim do período atual)
    pp = s["pending_plan"]
    assert (pp["id"], pp["name"], pp["monthly_credits"], pp["amount_cents"], pp["price_label"]) == ("creator", "Creator", 120, 2990, "R$ 29,90")
    assert pp["effective_at"] == s["current_period_end"] and pp["effective_at"]
    assert s["next_charge"] == {"at": s["current_period_end"], "amount_cents": 2990, "price_label": "R$ 29,90", "plan_id": "creator"}
    assert _balance(client, h) == 300  # créditos do novo plano só na próxima cobrança
    me = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]
    assert me["pending_plan"]["id"] == "creator" and me["plan_id"] == "pro"  # exibido de forma consistente
    # desfazer a troca volta ao valor atual
    s = client.post(f"{API}/subscriptions/change-plan", json={"plan_id": "pro"}, headers=h).json()["subscription"]
    assert s["pending_plan"] is None and s["next_charge"]["amount_cents"] == 5990


def test_local_payment_recorded_before_provider_and_marked_on_failure(client, asaas):
    from app.models import Payment
    u, h = make_user(subscriber=True)
    body = {"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF}
    assert client.post(f"{API}/payments/checkout", json=body, headers={**h, "Idempotency-Key": "ok"}).status_code in (200, 201)
    asaas.down = True
    r = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix"}, headers={**h, "Idempotency-Key": "down"})
    assert r.status_code >= 500
    with SessionLocal() as db:
        p = db.query(Payment).filter_by(user_id=u.id, idempotency_key="down").one()
        assert p.status == "rejected" and any(e.get("kind") == "create_failed" for e in p.events)
    with SessionLocal() as db:
        assert db.query(Payment).filter_by(user_id=u.id, status="approved").count() == 0
    # a tela reutiliza a mesma chave ao tentar de novo: refaz no mesmo registro e gera a cobrança
    asaas.down = False
    r = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix"}, headers={**h, "Idempotency-Key": "down"})
    assert r.status_code == 201 and r.json()["status"] == "pending" and r.json()["pix_qr_code"], r.text
    with SessionLocal() as db:
        assert db.query(Payment).filter_by(user_id=u.id, idempotency_key="down").count() == 1


def test_concurrent_creation_never_calls_provider_twice(client, asaas, monkeypatch):
    """Pedido repetido enquanto o primeiro ainda espera o Asaas: nem cobrança nem assinatura em dobro."""
    _, h = make_user(subscriber=True)
    _, hs = make_user()
    pay = {"url": f"{API}/payments/checkout", "json": {"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF},
           "headers": {**h, "Idempotency-Key": "dup"}}
    sub = {"url": f"{API}/subscriptions", "json": {"plan_id": "creator", "billing_cycle": "monthly", "cpf_cnpj": CPF}, "headers": hs}
    again = []
    for req, path in ((pay, "/payments"), (sub, "/subscriptions")):
        orig, seen = asaas.handler, []

        def during(r, orig=orig, seen=seen, req=req, path=path):
            if r.method == "POST" and r.url.path.endswith(path) and not seen:
                seen.append(1)
                again.append(client.post(**req).status_code)
            return orig(r)

        monkeypatch.setattr(AsaasProvider, "transport", httpx.MockTransport(during))
        assert client.post(**req).status_code in (200, 201)
        assert sum(1 for c in asaas.calls if c[:2] == ("POST", path)) == 1
    assert again == [409, 409]
