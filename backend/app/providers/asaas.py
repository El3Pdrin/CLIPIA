"""PaymentProvider: Asaas (API v3 oficial). Somente o backend acessa a API.

Referências (documentação oficial https://docs.asaas.com):
- Autenticação: header `access_token` + `User-Agent` (obrigatório em contas criadas a partir de 13/06/2024).
- Clientes: POST /v3/customers (name, cpfCnpj obrigatórios); GET /v3/customers?externalReference=... evita duplicar.
- Cobranças: POST /v3/payments (customer, billingType PIX|CREDIT_CARD|BOLETO, value, dueDate, externalReference);
  GET /v3/payments/{id}; GET /v3/payments?externalReference=... (recupera cobrança cuja resposta se perdeu); Pix: GET /v3/payments/{id}/pixQrCode (payload, encodedImage). Cartão e boleto são pagos
  na página do Asaas (invoiceUrl / bankSlipUrl): dados de cartão nunca passam pelo CLIPIA.
- Assinaturas: POST /v3/subscriptions (cycle MONTHLY|YEARLY, nextDueDate, externalReference);
  PUT /v3/subscriptions/{id} (value, updatePendingPayments); DELETE /v3/subscriptions/{id};
  GET /v3/subscriptions/{id}/payments; GET /v3/subscriptions?externalReference=... (sem removidas). Cobranças de assinatura trazem o campo `subscription`.
- Webhooks: token enviado no header `asaas-access-token`; entrega "ao menos uma vez" (deduplicar pelo id do evento).
- Status: CONFIRMED (pago, saldo ainda não disponível) e RECEIVED (recebido) = pago.
- Sandbox: POST /v3/sandbox/payment/{id}/confirm simula a confirmação (somente ASAAS_ENV=sandbox).
"""
import hmac
from datetime import timedelta

import httpx

from app.core.config import get_settings
from app.core.errors import ProviderError, ProviderNotConfigured
from app.models import utcnow
from app.providers.base import PaymentProvider

BILLING_TYPES = {"pix": "PIX", "card": "CREDIT_CARD", "boleto": "BOLETO"}
PAID = {"CONFIRMED", "RECEIVED", "RECEIVED_IN_CASH"}
# E6: só o estorno concluído e o chargeback aberto (valor retido pela adquirente) retiram créditos.
REVERSED = {"REFUNDED", "CHARGEBACK_REQUESTED", "CHARGEBACK_DISPUTE"}
# Em andamento, sem efeito nos créditos: o estorno pode ser negado/cancelado (PAYMENT_REFUND_DENIED) e a disputa vencida
# (AWAITING_CHARGEBACK_REVERSAL) termina em PAYMENT_CONFIRMED/RECEIVED, conforme a documentação do Asaas.
REVERSAL_PENDING = {"REFUND_REQUESTED", "REFUND_IN_PROGRESS", "AWAITING_CHARGEBACK_REVERSAL"}
UNPAID = {"OVERDUE"}


def normalize_status(raw: str | None, deleted: bool = False) -> str:
    """Status do Asaas → status interno (approved | pending | rejected | refunded | refund_pending)."""
    st = str(raw or "").upper()
    if st in REVERSED:
        return "refunded"
    if st in REVERSAL_PENDING:
        return "refund_pending"
    if st in PAID:
        return "approved"
    if deleted or st in UNPAID:
        return "rejected"
    return "pending"


def _value(cents: int) -> float:
    return round(cents / 100, 2)


class AsaasProvider(PaymentProvider):
    name = "asaas"
    needs_customer = True
    transport: httpx.BaseTransport | None = None  # testes: httpx.MockTransport (nenhuma chamada real)

    def __init__(self):
        s = get_settings()
        self.is_test = s.ASAAS_ENV == "sandbox"

    def configured(self) -> bool:
        return not get_settings().asaas_errors()

    def _http(self) -> httpx.Client:
        s = get_settings()
        errors = s.asaas_errors()
        if errors:
            raise ProviderNotConfigured("Pagamentos aguardando configuração do Asaas")
        if s.ENV == "test" and self.transport is None:
            # Testes automatizados nunca falam com o Asaas real: exigem a API simulada (transport).
            raise ProviderError("API real do Asaas bloqueada no ambiente de testes", provider=self.name)
        return httpx.Client(
            base_url=s.ASAAS_API_URL.rstrip("/"), timeout=30, transport=self.transport,
            headers={"access_token": s.ASAAS_API_KEY.get_secret_value(), "User-Agent": s.ASAAS_USER_AGENT,
                     "Accept": "application/json", "Content-Type": "application/json"},
        )

    def _call(self, method: str, path: str, error: str, **kw) -> dict:
        try:
            with self._http() as c:
                r = c.request(method, path, **kw)
                r.raise_for_status()
                return r.json() if r.content else {}
        except httpx.HTTPStatusError as e:
            code = None
            try:
                code = "; ".join(f'{x.get("code")}: {x.get("description")}' for x in (e.response.json().get("errors") or []))[:300]
            except Exception:  # resposta sem JSON: só o status HTTP (nunca a chave nem o corpo enviado)
                pass
            err = ProviderError(f"{error} (Asaas HTTP {e.response.status_code}{' ' + code if code else ''})",
                                provider=self.name)
            err.status_code = e.response.status_code  # permite distinguir 404 (inexistente) de falha temporária
            raise err from e
        except httpx.HTTPError as e:
            raise ProviderError(f"{error} (Asaas indisponível)", provider=self.name) from e

    # ---------- clientes
    def find_or_create_customer(self, *, user_id: str, name: str, email: str, cpf_cnpj: str | None) -> str:
        found = self._call("GET", "/customers", "Falha ao consultar cliente no Asaas",
                           params={"externalReference": user_id, "limit": 1})
        for c in found.get("data") or []:
            if not c.get("deleted"):
                return str(c["id"])
        if not cpf_cnpj:
            raise ProviderError("CPF ou CNPJ obrigatório para o primeiro pagamento", provider=self.name)
        d = self._call("POST", "/customers", "Falha ao cadastrar cliente no Asaas",
                       json={"name": name[:100], "cpfCnpj": cpf_cnpj, "email": email, "externalReference": user_id})
        return str(d["id"])

    # ---------- cobranças avulsas (pacotes adicionais)
    def create_checkout(self, *, payment, package, payer_email, customer_id: str | None = None, method: str = "pix"):
        billing = BILLING_TYPES[method]
        due = (utcnow() + timedelta(days=3 if method == "boleto" else 1)).date().isoformat()
        d = self._call("POST", "/payments", "Falha ao criar cobrança no Asaas", json={
            "customer": customer_id, "billingType": billing, "value": _value(payment.amount_cents), "dueDate": due,
            "description": f"{get_settings().BRAND_NAME} - {package['name']} ({package['credits']} créditos)"[:500],
            "externalReference": str(payment.id),
        })
        # Só o POST: o QR Code do Pix vem depois (checkout_extras), com o id já gravado no CLIPIA.
        return self._charge_data({**d, "billingType": d.get("billingType") or billing})

    def _charge_data(self, d: dict) -> dict:
        return {"provider_payment_id": str(d["id"]), "provider_status": d.get("status"), "checkout_url": d.get("invoiceUrl"),
                "bank_slip_url": d.get("bankSlipUrl"), "amount": d.get("value"), "billing_type": d.get("billingType")}

    def checkout_extras(self, provider_payment_id: str, billing_type: str | None) -> dict:
        """Complementos consultados DEPOIS da criação (QR Code do Pix). Falha aqui nunca significa 'cobrança não criada'."""
        if billing_type != "PIX":
            return {}
        q = self._call("GET", f"/payments/{provider_payment_id}/pixQrCode", "Falha ao gerar o QR Code Pix no Asaas")
        return {"pix_qr_code": q.get("payload"), "pix_qr_code_base64": q.get("encodedImage")}

    def find_payment_by_reference(self, reference: str) -> dict | None:
        """Cobrança já criada para este registro local (resposta da criação perdida). Nunca cria nada."""
        d = self._call("GET", "/payments", "Falha ao consultar cobrança no Asaas",
                       params={"externalReference": reference, "limit": 10})
        live = [p for p in d.get("data") or [] if not p.get("deleted") and p.get("externalReference") == reference]
        if not live:
            return None
        out = self._charge_data(live[0])
        out["duplicates"] = [str(p["id"]) for p in live[1:]]
        return out

    def get_payment(self, provider_payment_id):
        d = self._call("GET", f"/payments/{provider_payment_id}", "Falha ao consultar pagamento no Asaas")
        return {
            "id": str(d.get("id")),
            "status": normalize_status(d.get("status"), bool(d.get("deleted"))),
            "provider_status": d.get("status"),
            "external_reference": d.get("externalReference"),
            "transaction_amount": d.get("value"),
            "subscription_id": d.get("subscription"),
            "due_date": d.get("dueDate"),
            "deleted": bool(d.get("deleted")),
        }

    def verify_webhook(self, *, headers, query):
        tok = get_settings().ASAAS_WEBHOOK_TOKEN
        expected = tok.get_secret_value() if tok else ""
        got = {k.lower(): v for k, v in headers.items()}.get("asaas-access-token", "")
        return bool(expected) and len(expected) >= 32 and hmac.compare_digest(expected.encode(), str(got).encode())

    # ---------- assinaturas
    def create_subscription(self, *, subscription, plan, payer_email, amount_cents=None, frequency_months=1,
                            customer_id: str | None = None, method: str = "card"):
        s = get_settings()
        amount = amount_cents if amount_cents is not None else plan["price_cents"]
        cycle = "YEARLY" if frequency_months == 12 else "MONTHLY"
        d = self._call("POST", "/subscriptions", "Falha ao criar assinatura no Asaas", json={
            "customer": customer_id, "billingType": BILLING_TYPES[method], "value": _value(amount),
            "nextDueDate": utcnow().date().isoformat(), "cycle": cycle,
            "description": f"{s.BRAND_NAME} - Plano {plan['name']} {'anual' if cycle == 'YEARLY' else 'mensal'} "
                           f"({plan['monthly_credits']} créditos/mês)"[:500],
            "externalReference": str(subscription.id),
        })
        # Só o POST: a fatura da primeira cobrança vem depois (subscription_invoice), com o id já gravado no CLIPIA.
        return {"provider_subscription_id": str(d["id"]), "provider_status": d.get("status")}

    def subscription_invoice(self, provider_subscription_id: str) -> str | None:
        """Link da fatura da primeira cobrança pendente (consultado depois da criação)."""
        return (self.first_subscription_payment(provider_subscription_id) or {}).get("invoiceUrl")

    def list_active_subscriptions_by_reference(self, reference: str) -> list[dict]:
        """Todas as assinaturas ACTIVE (não removidas) com esta externalReference: varredura de órfãs."""
        d = self._call("GET", "/subscriptions", "Falha ao consultar assinaturas no Asaas",
                       params={"externalReference": reference, "status": "ACTIVE", "limit": 100})
        return [{"id": str(x["id"]), "date_created": str(x.get("dateCreated") or "")[:10] or None, "amount": x.get("value"),
                 "cycle": x.get("cycle")}
                for x in d.get("data") or [] if x.get("id") and not x.get("deleted")
                and str(x.get("status") or "").upper() == "ACTIVE" and x.get("externalReference") == reference]

    def find_subscription_by_reference(self, reference: str, created_since=None) -> dict | None:
        """Assinatura ATIVA criada para este registro local (resposta da criação perdida). Nunca cria nada.
        O registro local é reaproveitado entre assinaturas do mesmo usuário: só valem assinaturas ACTIVE, não removidas
        e criadas a partir de `created_since` (data da tentativa). Mais de uma candidata = ambígua (revisão manual)."""
        d = self._call("GET", "/subscriptions", "Falha ao consultar assinatura no Asaas",
                       params={"externalReference": reference, "status": "ACTIVE", "limit": 10})
        live = []
        for x in d.get("data") or []:
            if x.get("deleted") or str(x.get("status") or "").upper() != "ACTIVE" or x.get("externalReference") != reference:
                continue
            if created_since is not None:
                created = str(x.get("dateCreated") or "")[:10]
                if not created or created < created_since.isoformat():
                    continue
            live.append(x)
        if not live:
            return None
        if len(live) > 1:
            return {"ambiguous": True, "ids": sorted(str(x["id"]) for x in live)}
        s = live[0]
        return {"provider_subscription_id": str(s["id"]), "provider_status": s.get("status"), "amount": s.get("value"),
                "cycle": s.get("cycle")}

    def list_subscription_charges(self, provider_subscription_id: str) -> list[dict]:
        """Cobranças da assinatura no Asaas (reconciliação: renovações cujo webhook se perdeu)."""
        d = self._call("GET", f"/subscriptions/{provider_subscription_id}/payments", "Falha ao consultar cobranças da assinatura",
                       params={"limit": 100})
        return [{"id": str(p["id"]), "subscription_id": provider_subscription_id,
                 "status": normalize_status(p.get("status"), bool(p.get("deleted"))), "provider_status": p.get("status"),
                 "transaction_amount": p.get("value"), "due_date": p.get("dueDate"), "deleted": bool(p.get("deleted")),
                 "billing_type": p.get("billingType")}
                for p in d.get("data") or [] if p.get("id")]

    def first_subscription_payment(self, provider_subscription_id: str) -> dict | None:
        d = self._call("GET", f"/subscriptions/{provider_subscription_id}/payments", "Falha ao consultar cobranças da assinatura")
        items = [p for p in d.get("data") or [] if not p.get("deleted")]
        pending = [p for p in items if normalize_status(p.get("status")) == "pending"]
        return (pending or items or [None])[0]

    def update_subscription_amount(self, provider_subscription_id, amount_cents, reason):
        # updatePendingPayments: a próxima cobrança já gerada (ainda não paga) também passa a ter o novo valor.
        self._call("PUT", f"/subscriptions/{provider_subscription_id}", "Falha ao alterar o plano no Asaas",
                   json={"value": _value(amount_cents), "description": reason[:500], "updatePendingPayments": True})

    def get_subscription(self, provider_subscription_id):
        d = self._call("GET", f"/subscriptions/{provider_subscription_id}", "Falha ao consultar assinatura no Asaas")
        st = str(d.get("status") or "").upper()
        # A ativação acontece somente na primeira cobrança paga (apply_charge), nunca pelo status da assinatura.
        status = "cancelled" if d.get("deleted") or st in ("INACTIVE", "EXPIRED") else "pending"
        return {"id": str(d.get("id")), "status": status, "provider_status": st, "external_reference": d.get("externalReference"),
                "next_payment_date": d.get("nextDueDate")}

    def cancel_subscription(self, provider_subscription_id):
        self._call("DELETE", f"/subscriptions/{provider_subscription_id}", "Falha ao cancelar assinatura no Asaas")

    def get_subscription_charge(self, charge_id):
        info = self.get_payment(charge_id)
        return {"id": info["id"], "subscription_id": info["subscription_id"], "status": info["status"],
                "provider_status": info["provider_status"], "transaction_amount": info["transaction_amount"],
                "due_date": info.get("due_date"), "deleted": info.get("deleted", False)}

    # ---------- devolução (documentação: POST /v3/payments/{id}/refund e DELETE /v3/payments/{id})
    def refund_payment(self, provider_payment_id: str, description: str) -> dict:
        """Estorno total (sem `value`) de cobrança Pix ou cartão paga. Boleto tem fluxo próprio que depende do pagador
        (POST /payments/{id}/bankSlip/refund): não é feito automaticamente — vai para revisão manual."""
        d = self._call("POST", f"/payments/{provider_payment_id}/refund", "Falha ao estornar a cobrança no Asaas",
                       json={"description": description[:500]})
        return {"id": str(d.get("id") or provider_payment_id), "provider_status": d.get("status")}

    def delete_payment(self, provider_payment_id: str) -> bool:
        d = self._call("DELETE", f"/payments/{provider_payment_id}", "Falha ao remover a cobrança no Asaas")
        return bool(d.get("deleted"))

    # ---------- somente Sandbox
    def sandbox_confirm(self, provider_payment_id: str) -> None:
        if not self.is_test:
            raise ProviderError("Simulação disponível somente no Sandbox", provider=self.name)
        self._call("POST", f"/sandbox/payment/{provider_payment_id}/confirm", "Falha ao simular pagamento no Sandbox")
