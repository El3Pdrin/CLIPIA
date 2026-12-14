"""PaymentProvider: Mercado Pago (API REST oficial) e Mock.

Referências (documentação oficial Mercado Pago):
- Pix (Checkout API): POST /v1/payments com payment_method_id="pix" e header
  X-Idempotency-Key; QR em point_of_interaction.transaction_data.{qr_code,qr_code_base64,ticket_url}.
- Cartão (Checkout Pro): POST /checkout/preferences (items: title, quantity, unit_price, currency_id).
- Consulta: GET /v1/payments/{id}. Autenticação: Authorization: Bearer <ACCESS_TOKEN>.
- Webhook: header x-signature "ts=...,v1=..." + x-request-id; data.id na query.
- Assinaturas: POST /preapproval (auto_recurring mensal, external_reference, back_url) → init_point;
  GET/PUT /preapproval/{id} (status "cancelled" cancela); cobranças: GET /authorized_payments/{id}
  (preapproval_id + payment.status). Webhooks: tópicos subscription_preapproval e
  subscription_authorized_payment (configurados no painel do Mercado Pago).
"""
import hashlib
import hmac
import uuid

import httpx

from app.core.config import get_settings
from app.core.errors import ProviderError, ProviderNotConfigured
from app.providers.base import PaymentProvider


def mp_signature_manifest(data_id: str, request_id: str, ts: str) -> str:
    parts = []
    if data_id:
        parts.append(f"id:{data_id.lower() if data_id.isalnum() else data_id};")
    if request_id:
        parts.append(f"request-id:{request_id};")
    if ts:
        parts.append(f"ts:{ts};")
    return "".join(parts)


def parse_x_signature(value: str) -> tuple[str | None, str | None]:
    ts = v1 = None
    for part in (value or "").split(","):
        k, _, v = part.strip().partition("=")
        if k == "ts":
            ts = v
        elif k == "v1":
            v1 = v
    return ts, v1


def compute_mp_signature(secret: str, data_id: str, request_id: str, ts: str) -> str:
    return hmac.new(secret.encode(), mp_signature_manifest(data_id, request_id, ts).encode(), hashlib.sha256).hexdigest()


def verify_mp_signature(secret: str | None, headers: dict, query: dict) -> bool:
    if not secret:
        return False
    h = {k.lower(): v for k, v in headers.items()}
    ts, v1 = parse_x_signature(h.get("x-signature", ""))
    data_id = query.get("data.id") or query.get("id") or ""
    if not ts or not v1:
        return False
    expected = compute_mp_signature(secret, data_id, h.get("x-request-id", ""), ts)
    return hmac.compare_digest(expected, v1)


class MercadoPagoProvider(PaymentProvider):
    name = "mercadopago"

    def configured(self) -> bool:
        s = get_settings()
        return bool(s.MERCADOPAGO_ACCESS_TOKEN and s.MERCADOPAGO_WEBHOOK_SECRET)

    def _http(self) -> httpx.Client:
        s = get_settings()
        if not self.configured():
            raise ProviderNotConfigured("Mercado Pago aguardando configuração")
        return httpx.Client(
            base_url=s.MERCADOPAGO_API_BASE,
            timeout=30,
            headers={"Authorization": f"Bearer {s.MERCADOPAGO_ACCESS_TOKEN}", "Content-Type": "application/json"},
        )

    def create_checkout(self, *, payment, package, payer_email):
        s = get_settings()
        amount = round(payment.amount_cents / 100, 2)
        notification_url = f"{s.API_PUBLIC_URL.rstrip('/')}/api/v1/payments/webhook/mercadopago"
        title = f"{s.BRAND_NAME} - {package['credits']} créditos ({package['name']})"
        try:
            with self._http() as c:
                if payment.method == "pix":
                    r = c.post(
                        "/v1/payments",
                        headers={"X-Idempotency-Key": str(payment.id)},
                        json={
                            "transaction_amount": amount,
                            "description": title,
                            "payment_method_id": "pix",
                            "payer": {"email": payer_email},
                            "external_reference": str(payment.id),
                            "notification_url": notification_url,
                        },
                    )
                    r.raise_for_status()
                    d = r.json()
                    td = (d.get("point_of_interaction") or {}).get("transaction_data") or {}
                    return {
                        "provider_payment_id": str(d["id"]),
                        "provider_status": d.get("status"),
                        "pix_qr_code": td.get("qr_code"),
                        "pix_qr_code_base64": td.get("qr_code_base64"),
                        "checkout_url": td.get("ticket_url"),
                    }
                front = s.FRONTEND_URL.rstrip("/")
                r = c.post(
                    "/checkout/preferences",
                    headers={"X-Idempotency-Key": str(payment.id)},
                    json={
                        "items": [{"id": package["id"], "title": title, "quantity": 1, "unit_price": amount, "currency_id": "BRL"}],
                        "external_reference": str(payment.id),
                        "notification_url": notification_url,
                        "back_urls": {
                            "success": f"{front}/app/creditos?status=success",
                            "pending": f"{front}/app/creditos?status=pending",
                            "failure": f"{front}/app/creditos?status=failure",
                        },
                        "auto_return": "approved",
                    },
                )
                r.raise_for_status()
                d = r.json()
                return {"preference_id": d.get("id"), "checkout_url": d.get("init_point")}
        except httpx.HTTPStatusError as e:
            raise ProviderError(f"Mercado Pago HTTP {e.response.status_code}", provider=self.name) from e
        except httpx.HTTPError as e:
            raise ProviderError("Mercado Pago indisponível", provider=self.name) from e

    def get_payment(self, provider_payment_id):
        try:
            with self._http() as c:
                r = c.get(f"/v1/payments/{provider_payment_id}")
                r.raise_for_status()
                d = r.json()
        except httpx.HTTPError as e:
            raise ProviderError("Falha ao consultar pagamento no Mercado Pago", provider=self.name) from e
        return {
            "id": str(d.get("id")),
            "status": d.get("status"),
            "status_detail": d.get("status_detail"),
            "external_reference": d.get("external_reference"),
            "transaction_amount": d.get("transaction_amount"),
            "currency_id": d.get("currency_id"),
        }

    def verify_webhook(self, *, headers, query):
        return verify_mp_signature(get_settings().MERCADOPAGO_WEBHOOK_SECRET, headers, query)

    def _call(self, method: str, path: str, error: str, **kw) -> dict:
        try:
            with self._http() as c:
                r = c.request(method, path, **kw)
                r.raise_for_status()
                return r.json()
        except httpx.HTTPStatusError as e:
            raise ProviderError(f"{error} (HTTP {e.response.status_code})", provider=self.name) from e
        except httpx.HTTPError as e:
            raise ProviderError(error, provider=self.name) from e

    def create_subscription(self, *, subscription, plan, payer_email, amount_cents=None, frequency_months=1):
        s = get_settings()
        amount = amount_cents if amount_cents is not None else plan["price_cents"]
        cycle = "anual" if frequency_months == 12 else "mensal"
        d = self._call("POST", "/preapproval", "Falha ao criar assinatura no Mercado Pago",
                       headers={"X-Idempotency-Key": f"sub-{subscription.id}-{plan['id']}-{frequency_months}-{len(subscription.events or [])}"},
                       json={
                           "reason": f"{s.BRAND_NAME} - Plano {plan['name']} {cycle} ({plan['monthly_credits']} créditos/mês)",
                           "external_reference": str(subscription.id),
                           "payer_email": payer_email,
                           "back_url": f"{s.FRONTEND_URL.rstrip('/')}/app/creditos?assinatura=retorno",
                           "auto_recurring": {"frequency": frequency_months, "frequency_type": "months",
                                              "transaction_amount": round(amount / 100, 2), "currency_id": "BRL"},
                           "status": "pending",
                       })
        return {"provider_subscription_id": str(d.get("id")), "checkout_url": d.get("init_point"), "provider_status": d.get("status")}

    def update_subscription_amount(self, provider_subscription_id, amount_cents, reason):
        self._call("PUT", f"/preapproval/{provider_subscription_id}", "Falha ao alterar o plano no Mercado Pago",
                   json={"reason": reason[:250], "auto_recurring": {"transaction_amount": round(amount_cents / 100, 2), "currency_id": "BRL"}})

    def get_subscription(self, provider_subscription_id):
        d = self._call("GET", f"/preapproval/{provider_subscription_id}", "Falha ao consultar assinatura no Mercado Pago")
        return {"id": str(d.get("id")), "status": d.get("status"), "external_reference": d.get("external_reference"),
                "next_payment_date": d.get("next_payment_date")}

    def cancel_subscription(self, provider_subscription_id):
        self._call("PUT", f"/preapproval/{provider_subscription_id}", "Falha ao cancelar assinatura no Mercado Pago",
                   json={"status": "cancelled"})

    def get_subscription_charge(self, charge_id):
        d = self._call("GET", f"/authorized_payments/{charge_id}", "Falha ao consultar cobrança da assinatura")
        pay = d.get("payment") or {}
        st = pay.get("status")
        status = {"approved": "approved", "rejected": "rejected", "cancelled": "rejected",
                  "refunded": "refunded", "charged_back": "refunded"}.get(st, "pending")
        return {"id": str(d.get("id")), "subscription_id": str(d.get("preapproval_id")), "status": status,
                "provider_status": st or d.get("status"), "transaction_amount": d.get("transaction_amount")}


class MockPaymentProvider(PaymentProvider):
    """Mock: nenhum dinheiro real. Aprovação só via /payments/{id}/mock-approve."""

    name = "mock"
    is_mock = True
    _store: dict[str, dict] = {}

    def create_checkout(self, *, payment, package, payer_email):
        pid = f"mock-{uuid.uuid4().hex[:12]}"
        self._store[pid] = {"id": pid, "status": "pending", "external_reference": str(payment.id), "transaction_amount": payment.amount_cents / 100}
        data = {"provider_payment_id": pid, "provider_status": "pending"}
        if payment.method == "pix":
            data |= {"pix_qr_code": f"MOCK-PIX-{pid}-SEM-VALOR-REAL", "pix_qr_code_base64": None}
        return data

    def set_status(self, provider_payment_id: str, status: str):
        self._store.setdefault(provider_payment_id, {"id": provider_payment_id})["status"] = status

    def get_payment(self, provider_payment_id):
        d = self._store.get(provider_payment_id)
        if not d:
            raise ProviderError("Pagamento mock não encontrado", provider=self.name)
        return dict(d)

    def verify_webhook(self, *, headers, query):
        secret = get_settings().MERCADOPAGO_WEBHOOK_SECRET
        return verify_mp_signature(secret, headers, query) if secret else False

    _subs: dict[str, dict] = {}
    _charges: dict[str, dict] = {}

    def create_subscription(self, *, subscription, plan, payer_email, amount_cents=None, frequency_months=1):
        sid = f"mock-sub-{uuid.uuid4().hex[:12]}"
        self._subs[sid] = {"id": sid, "status": "pending", "external_reference": str(subscription.id), "next_payment_date": None,
                           "amount_cents": amount_cents if amount_cents is not None else plan["price_cents"],
                           "frequency_months": frequency_months}
        return {"provider_subscription_id": sid, "checkout_url": None, "provider_status": "pending"}

    def update_subscription_amount(self, provider_subscription_id, amount_cents, reason):
        self._subs.setdefault(provider_subscription_id, {"id": provider_subscription_id})["amount_cents"] = amount_cents

    def set_subscription_status(self, sid: str, status: str):
        self._subs.setdefault(sid, {"id": sid})["status"] = status

    def get_subscription(self, provider_subscription_id):
        d = self._subs.get(provider_subscription_id)
        if not d:
            raise ProviderError("Assinatura mock não encontrada", provider=self.name)
        return dict(d)

    def cancel_subscription(self, provider_subscription_id):
        self.set_subscription_status(provider_subscription_id, "cancelled")

    def add_charge(self, sid: str, amount_cents: int, status: str = "approved", due_date=None) -> str:
        cid = f"mock-charge-{uuid.uuid4().hex[:12]}"
        self._charges[cid] = {"id": cid, "subscription_id": sid, "status": status, "provider_status": status,
                              "transaction_amount": amount_cents / 100, "due_date": due_date}
        return cid

    def get_subscription_charge(self, charge_id):
        d = self._charges.get(charge_id)
        if not d:
            raise ProviderError("Cobrança mock não encontrada", provider=self.name)
        return dict(d)
