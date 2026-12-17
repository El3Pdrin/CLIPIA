"""Resposta perdida na criação e webhook perdido (API do Asaas simulada; nenhuma chamada real)."""
import uuid
from datetime import timedelta

from sqlalchemy import update

from app.core.db import SessionLocal
from app.models import Payment, Subscription, utcnow
from app.services import maintenance
from tests.conftest import make_user
from tests.test_asaas import API, CPF, _balance, _wh, asaas  # noqa: F401  (fixture)


def _posts(fake, path):
    return sum(1 for c in fake.calls if c[:2] == ("POST", path))


def _age(model, **where):
    """Simula a passagem do tempo (a reconciliação ignora registros alterados há menos de 10 minutos e espera o
    intervalo do backoff entre consultas ao mesmo registro)."""
    with SessionLocal() as db:
        db.execute(update(model).filter_by(**where).values(updated_at=utcnow() - timedelta(minutes=30), next_reconcile_at=None))
        db.commit()


def _reconcile():
    return maintenance.payments_reconcile_tick()


def test_lost_response_charge_is_adopted_immediately_without_second_charge(client, asaas):
    u, h = make_user(subscriber=True)
    asaas.lose.add("/payments")
    r = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF},
                    headers={**h, "Idempotency-Key": "lost1"})
    assert r.status_code == 201 and r.json()["status"] == "pending" and r.json()["pix_qr_code"], r.text
    assert _posts(asaas, "/payments") == 1
    with SessionLocal() as db:
        p = db.query(Payment).filter_by(user_id=u.id, idempotency_key="lost1").one()
        assert p.provider_payment_id in asaas.payments and any(e["kind"] == "recovered" for e in p.events)
    # mesma chave de novo: devolve o mesmo pagamento, sem nova cobrança
    client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix"}, headers={**h, "Idempotency-Key": "lost1"})
    assert _posts(asaas, "/payments") == 1


def test_retry_after_lost_response_reuses_charge_and_never_creates_without_checking(client, asaas):
    u, h = make_user(subscriber=True)
    body, hk = {"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF}, {**h, "Idempotency-Key": "lost2"}
    asaas.lose.add("/payments")
    asaas.list_down = True  # nem a busca responde: resultado desconhecido
    assert client.post(f"{API}/payments/checkout", json=body, headers=hk).status_code >= 500
    with SessionLocal() as db:
        p = db.query(Payment).filter_by(user_id=u.id, idempotency_key="lost2").one()
        assert p.status == "rejected" and p.events[-1]["kind"] == "create_failed" and p.events[-1]["uncertain"]
    # nova tentativa com a busca ainda fora do ar: erro, e NENHUMA cobrança nova
    assert client.post(f"{API}/payments/checkout", json=body, headers=hk).status_code >= 500
    assert _posts(asaas, "/payments") == 1
    # busca volta: a cobrança existente é adotada (sem segunda cobrança) e o pagamento credita uma única vez
    asaas.list_down = False
    r = client.post(f"{API}/payments/checkout", json=body, headers=hk)
    assert r.status_code == 201 and r.json()["status"] == "pending" and r.json()["pix_qr_code"], r.text
    assert _posts(asaas, "/payments") == 1
    pay_id = next(iter(k for k, v in asaas.payments.items() if v.get("externalReference") == r.json()["id"]))
    asaas.payments[pay_id]["status"] = "RECEIVED"
    _wh(client, "PAYMENT_RECEIVED", pay_id)
    _wh(client, "PAYMENT_CONFIRMED", pay_id)
    assert _balance(client, h) == 100


def test_reconcile_recovers_lost_charge_paid_before_any_retry(client, asaas):
    u, h = make_user(subscriber=True)
    asaas.lose.add("/payments")
    asaas.list_down = True
    client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF},
                headers={**h, "Idempotency-Key": "lost3"})
    asaas.list_down = False
    pay_id = next(iter(asaas.payments))
    asaas.payments[pay_id]["status"] = "RECEIVED"  # cliente pagou o Pix; o webhook nunca chegou
    assert _reconcile()["payments"]["recovered"] == 0  # alterado há pouco: ainda não reconcilia
    _age(Payment, user_id=u.id, idempotency_key="lost3")
    out = _reconcile()["payments"]
    assert out["recovered"] == 1 and _balance(client, h) == 100
    _age(Payment, user_id=u.id, idempotency_key="lost3")
    _reconcile()
    assert _balance(client, h) == 100 and _posts(asaas, "/payments") == 1


def test_reconcile_applies_payment_whose_webhook_was_lost_once(client, asaas):
    u, h = make_user(subscriber=True)
    r = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF},
                    headers={**h, "Idempotency-Key": "wh1"}).json()
    pay_id = next(k for k, v in asaas.payments.items() if v.get("externalReference") == r["id"])
    _age(Payment, id=uuid.UUID(r["id"]))
    _reconcile()
    assert _balance(client, h) == 0  # ainda PENDING na API: nenhum crédito
    asaas.payments[pay_id]["status"] = "CONFIRMED"
    _age(Payment, id=uuid.UUID(r["id"]))
    assert _reconcile()["payments"]["updated"] == 1 and _balance(client, h) == 100
    _wh(client, "PAYMENT_CONFIRMED", pay_id)  # webhook atrasado chega depois: sem crédito duplicado
    assert _balance(client, h) == 100


def test_lost_subscription_response_is_adopted_and_mismatched_orphan_canceled(client, asaas):
    u, h = make_user()
    asaas.lose.add("/subscriptions")
    r = client.post(f"{API}/subscriptions", json={"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF},
                    headers=h)
    assert r.status_code in (200, 201) and r.json()["subscription"]["checkout_url"], r.text
    assert _posts(asaas, "/subscriptions") == 1

    u2, h2 = make_user()
    asaas.lose.add("/subscriptions")
    asaas.list_down = True
    sub_body = {"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF}
    assert client.post(f"{API}/subscriptions", json=sub_body, headers=h2).status_code >= 500
    assert client.post(f"{API}/subscriptions", json=sub_body, headers=h2).status_code >= 500  # sem busca: não cria
    assert _posts(asaas, "/subscriptions") == 2
    asaas.list_down = False
    # pede outro plano: a assinatura órfã (creator) é cancelada no Asaas antes de criar a nova
    r = client.post(f"{API}/subscriptions", json={**sub_body, "plan_id": "pro"}, headers=h2)
    assert r.status_code in (200, 201), r.text
    with SessionLocal() as db:
        ref = str(db.query(Subscription).filter_by(user_id=u2.id).one().id)
    live = [s for s in asaas.subs.values() if s["externalReference"] == ref and not s.get("deleted")]
    assert len(live) == 1 and live[0]["value"] != 29.9
    assert len([s for s in asaas.subs.values() if s["externalReference"] == ref]) == 2


def test_reconcile_recovers_lost_subscription_and_applies_renewal_once(client, asaas):
    u, h = make_user()
    asaas.lose.add("/subscriptions")
    asaas.list_down = True
    client.post(f"{API}/subscriptions", json={"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF},
                headers=h)
    asaas.list_down = False
    _age(Subscription, user_id=u.id)
    assert _reconcile()["subscriptions"]["recovered"] == 1
    sid = next(iter(asaas.subs))
    first = next(k for k, v in asaas.payments.items() if v.get("subscription") == sid)
    asaas.payments[first]["status"] = "RECEIVED"  # primeira cobrança paga, webhook perdido
    _age(Subscription, user_id=u.id)  # próxima rodada (checkout ainda pendente é consultado com intervalo)
    assert _reconcile()["subscriptions"]["charges_applied"] == 1
    s = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]
    assert s["status"] == "active" and _balance(client, h) == 120
    _reconcile()
    assert _balance(client, h) == 120  # idempotente
    # renovação paga com webhook perdido, perto do fim do período
    with SessionLocal() as db:
        db.execute(update(Subscription).filter_by(user_id=u.id).values(current_period_end=utcnow() + timedelta(days=1)))
        db.commit()
    nxt = asaas.add_sub_payment(sid)
    asaas.payments[nxt]["status"] = "CONFIRMED"
    _reconcile()
    _reconcile()
    _wh(client, "PAYMENT_CONFIRMED", nxt)  # webhook atrasado
    assert _balance(client, h) == 240
    assert _posts(asaas, "/subscriptions") == 1


# ---------- correções da auditoria (P1, P2, P3, P5, P9)

def _lost_sub(client, asaas, h, plan="creator"):
    asaas.lose.add("/subscriptions")
    asaas.list_down = True
    client.post(f"{API}/subscriptions", json={"plan_id": plan, "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF},
                headers=h)
    asaas.list_down = False


def _sub_of(user_id):
    with SessionLocal() as db:
        return db.query(Subscription).filter_by(user_id=user_id).one()


def test_old_inactive_or_older_subscription_with_same_reference_is_never_adopted_nor_canceled(client, asaas):
    """O registro local é reaproveitado entre assinaturas: só vale a assinatura ATIVA criada nesta tentativa."""
    u, h = make_user()
    with SessionLocal() as db:  # registro de uma assinatura anterior (encerrada)
        from app.services import credits  # noqa: F401
        sub = Subscription(user_id=u.id, plan_id="creator", status="canceled", provider="asaas", monthly_credits=120,
                           amount_cents=2990, events=[])
        db.add(sub)
        db.commit()
        ref = str(sub.id)
    asaas.subs["sub_old_inactive"] = {"id": "sub_old_inactive", "status": "INACTIVE", "externalReference": ref,
                                      "value": 29.9, "cycle": "MONTHLY", "dateCreated": "2026-01-10"}
    asaas.subs["sub_old_active"] = {"id": "sub_old_active", "status": "ACTIVE", "externalReference": ref,
                                    "value": 29.9, "cycle": "MONTHLY", "dateCreated": "2026-01-10"}
    asaas.lose.add("/subscriptions")
    r = client.post(f"{API}/subscriptions", json={"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF},
                    headers=h)
    assert r.status_code in (200, 201), r.text
    new_id = next(k for k, v in asaas.subs.items() if k.startswith("sub_0"))
    assert _sub_of(u.id).provider_subscription_id == new_id
    assert not asaas.subs["sub_old_inactive"].get("deleted") and not asaas.subs["sub_old_active"].get("deleted")
    assert not [c for c in asaas.calls if c[0] == "DELETE"]


def test_two_active_candidates_go_to_manual_review_without_adopting_or_canceling(client, asaas):
    u, h = make_user()
    _lost_sub(client, asaas, h)
    ref = str(_sub_of(u.id).id)
    asaas.subs["sub_twin"] = {"id": "sub_twin", "status": "ACTIVE", "externalReference": ref, "value": 29.9,
                              "cycle": "MONTHLY", "dateCreated": __import__("datetime").date.today().isoformat()}
    r = client.post(f"{API}/subscriptions", json={"plan_id": "creator", "billing_cycle": "monthly", "method": "pix"}, headers=h)
    assert r.status_code == 409 and r.json()["code"] == "subscription_review"
    _age(Subscription, user_id=u.id)
    _reconcile()
    _reconcile()
    sub = _sub_of(u.id)
    assert sub.provider_subscription_id is None and not [c for c in asaas.calls if c[0] == "DELETE"]
    assert sum(1 for e in sub.events if e["kind"] == "needs_review") == 1  # registrado uma vez, sem ruído
    assert _posts(asaas, "/subscriptions") == 1


def test_reconcile_rereads_subscription_changed_after_it_was_loaded(client, asaas):
    """P2: dados antigos em memória nunca são usados (upgrade aplicado por outro processo durante a rodada)."""
    from app.services import subscriptions as subs_svc

    u, h = make_user()
    client.post(f"{API}/subscriptions", json={"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF},
                headers=h)
    sid = next(iter(asaas.subs))
    first = next(k for k, v in asaas.payments.items() if v.get("subscription") == sid)
    asaas.payments[first]["status"] = "RECEIVED"
    _wh(client, "PAYMENT_RECEIVED", first)
    with SessionLocal() as stale:
        stale.query(Subscription).filter_by(user_id=u.id).one()  # cópia antiga fica na sessão da rodada
        stale.commit()  # encerra a transação (expire_on_commit=False: a cópia antiga continua na sessão)
        with SessionLocal() as other:  # outro processo aplica um upgrade: novo valor e créditos
            other.execute(update(Subscription).filter_by(user_id=u.id).values(
                plan_id="pro", amount_cents=4990, monthly_credits=300, current_period_end=utcnow() + timedelta(days=1)))
            other.commit()
        nxt = asaas.add_sub_payment(sid, value=49.9)
        asaas.payments[nxt]["status"] = "CONFIRMED"
        assert subs_svc.reconcile(stale)["charges_applied"] == 1
    with SessionLocal() as db:
        p = db.query(Payment).filter_by(idempotency_key=f"subcharge:{nxt}").one()
        assert p.status == "approved" and p.amount_cents == 4990 and p.credits == 300
    assert _sub_of(u.id).plan_id == "pro"


def test_reconcile_skips_subscription_the_user_changed_meanwhile(client, asaas):
    """P3: a rodada confere as condições de novo sob a trava; nunca cancela a assinatura nova do usuário."""
    from app.services import subscriptions as subs_svc

    u, h = make_user()
    _lost_sub(client, asaas, h)
    _age(Subscription, user_id=u.id)
    with SessionLocal() as stale:
        stale.query(Subscription).filter_by(user_id=u.id).one()
        stale.commit()
        with SessionLocal() as other:  # o usuário trocou de plano: nova assinatura S2 gravada agora
            other.execute(update(Subscription).filter_by(user_id=u.id).values(
                provider_subscription_id="sub_user_new", plan_id="pro", amount_cents=4990, updated_at=utcnow()))
            other.commit()
        out = subs_svc.reconcile(stale)
    assert out["recovered"] == 0 and out["orphans_canceled"] == 0
    assert not [c for c in asaas.calls if c[0] == "DELETE"]


def test_repeated_reconcile_keeps_history_and_audits_mismatch_once(client, asaas):
    """P5: consultas sem mudança não gravam eventos; divergência de valor é auditada uma vez e sai da fila."""
    from app.models import AdminAuditLog as AuditLog

    u, h = make_user(subscriber=True)
    r = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "boleto", "cpf_cnpj": CPF},
                    headers={**h, "Idempotency-Key": "ev1"}).json()
    pay_id = next(k for k, v in asaas.payments.items() if v.get("externalReference") == r["id"])
    for _ in range(3):
        _age(Payment, id=uuid.UUID(r["id"]))
        _reconcile()
    with SessionLocal() as db:
        p = db.get(Payment, uuid.UUID(r["id"]))
        kinds = [e["kind"] for e in p.events]
        assert kinds.count("status") <= 1 and "creating" in kinds and "created" in kinds
    asaas.payments[pay_id].update(status="RECEIVED", value=1.0)  # valor divergente: nunca credita
    for _ in range(3):
        _age(Payment, id=uuid.UUID(r["id"]))
        _reconcile()
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action="payment.amount_mismatch", target_id=r["id"]).count() == 1
    assert _balance(client, h) == 0


def test_reconcile_task_runs_one_round_at_a_time(monkeypatch):
    """P9: trava no Redis; uma rodada atrasada/reentregue não roda em paralelo com outra."""
    import redis

    from app.workers import tasks

    store = {}

    class FakeRedis:
        def set(self, k, v, nx=False, ex=None):
            if nx and k in store:
                return None
            store[k] = v.encode()
            return True

        def get(self, k):
            return store.get(k)

        def delete(self, k):
            store.pop(k, None)

    monkeypatch.setattr(redis.Redis, "from_url", classmethod(lambda cls, *a, **k: FakeRedis()))
    calls = []
    monkeypatch.setattr(tasks.maintenance, "payments_reconcile_tick", lambda deadline=None: calls.append(deadline) or {"ok": 1})
    store[tasks.RECONCILE_LOCK] = b"outra"
    assert tasks.payments_reconcile_task.run() == {"skipped": "outra rodada em andamento"} and not calls
    store.clear()
    assert tasks.payments_reconcile_task.run() == {"ok": 1} and calls and calls[0] is not None
    assert tasks.RECONCILE_LOCK not in store  # trava liberada ao terminar


# ---------- P7: id externo gravado antes das consultas complementares

def test_pix_qr_failure_after_charge_created_keeps_charge_and_refetches_later(client, asaas):
    u, h = make_user(subscriber=True)
    asaas.qr_down = True
    hk = {**h, "Idempotency-Key": "qr1"}
    r = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF}, headers=hk)
    assert r.status_code == 201 and r.json()["status"] == "pending" and not r.json()["pix_qr_code"], r.text
    with SessionLocal() as db:
        p = db.query(Payment).filter_by(user_id=u.id, idempotency_key="qr1").one()
        assert p.provider_payment_id in asaas.payments and p.events[-1]["kind"] == "extras_failed"
    # nova tentativa com a mesma chave: mesma cobrança, nenhum POST novo
    client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix"}, headers=hk)
    assert _posts(asaas, "/payments") == 1
    asaas.qr_down = False
    got = client.get(f"{API}/payments/{r.json()['id']}", headers=h).json()  # a tela consulta: o QR Code chega
    assert got["pix_qr_code"] == "00020126-PIX" and got["status"] == "pending"
    assert _posts(asaas, "/payments") == 1


def test_invoice_failure_after_subscription_created_never_recreates_it(client, asaas):
    u, h = make_user()
    asaas.invoice_down = True
    body = {"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF}
    r = client.post(f"{API}/subscriptions", json=body, headers=h)
    assert r.status_code in (200, 201) and r.json()["subscription"]["status"] == "pending", r.text
    sid = next(iter(asaas.subs))
    assert _sub_of(u.id).provider_subscription_id == sid
    r = client.post(f"{API}/subscriptions", json=body, headers=h)  # usuário clica de novo
    assert r.status_code in (200, 201)
    assert _posts(asaas, "/subscriptions") == 1 and not [c for c in asaas.calls if c[0] == "DELETE"]
    asaas.invoice_down = False
    s = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]
    assert s["checkout_url"] and _sub_of(u.id).provider_subscription_id == sid


def test_upgrade_qr_failure_keeps_single_charge_and_refetches(client, asaas):
    u, h = make_user()
    client.post(f"{API}/subscriptions", json={"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF},
                headers=h)
    sid = next(iter(asaas.subs))
    first = next(k for k, v in asaas.payments.items() if v.get("subscription") == sid)
    asaas.payments[first]["status"] = "RECEIVED"
    _wh(client, "PAYMENT_RECEIVED", first)
    asaas.qr_down = True
    r = client.post(f"{API}/subscriptions/upgrade", json={"plan_id": "pro", "method": "pix"}, headers=h)
    assert r.status_code == 201, r.text
    up = r.json()["subscription"]["pending_upgrade"]
    assert up and up["payment_id"] and not up["pix_qr_code"]
    asaas.qr_down = False
    up = client.get(f"{API}/subscriptions/me", headers=h).json()["subscription"]["pending_upgrade"]
    assert up["pix_qr_code"] == "00020126-PIX"
    assert _posts(asaas, "/payments") == 1


# ---------- P8: assinaturas órfãs

def _age_sub_events(user_id, hours=2):
    """Simula o tempo passando: eventos e updated_at da assinatura ficam `hours` mais antigos."""
    from datetime import datetime

    with SessionLocal() as db:
        sub = db.query(Subscription).filter_by(user_id=user_id).one()
        sub.events = [{**e, "ts": (datetime.fromisoformat(e["ts"]) - timedelta(hours=hours)).isoformat()} if e.get("ts") else e
                      for e in sub.events]
        sub.updated_at = utcnow() - timedelta(hours=hours)
        db.commit()


def test_orphan_hidden_from_search_is_canceled_with_confirmation(client, asaas):
    from app.models import AdminAuditLog

    u, h = make_user()
    asaas.list_down = True  # a busca logo após a falha não responde
    asaas.lose.add("/subscriptions")
    body = {"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF}
    assert client.post(f"{API}/subscriptions", json=body, headers=h).status_code >= 500
    s1 = next(iter(asaas.subs))
    asaas.list_down = False
    asaas.unlisted.add(s1)  # atraso do gateway: S1 ainda não aparece
    assert client.post(f"{API}/subscriptions", json=body, headers=h).status_code in (200, 201)
    s2 = _sub_of(u.id).provider_subscription_id
    assert s2 and s2 != s1
    asaas.unlisted.discard(s1)
    assert _reconcile()["subscriptions"].get("orphans_scanned", 0) == 0  # ainda assentando (30 min)
    _age_sub_events(u.id)
    out = _reconcile()["subscriptions"]
    assert out["orphans_canceled"] == 1
    assert asaas.subs[s1].get("deleted") and not asaas.subs[s2].get("deleted")
    with SessionLocal() as db:
        assert db.query(AdminAuditLog).filter_by(action="subscription.orphan_canceled").count() == 1
    for _ in range(3):  # varreduras seguintes: nada mais é cancelado, e a varredura encerra
        _age_sub_events(u.id)
        _reconcile()
    assert sum(1 for c in asaas.calls if c[0] == "DELETE") == 1


def test_paid_orphan_goes_to_review_and_webhook_flags_it(client, asaas):
    from app.models import AdminAuditLog

    u, h = make_user()
    asaas.list_down = True
    asaas.lose.add("/subscriptions")
    body = {"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF}
    client.post(f"{API}/subscriptions", json=body, headers=h)
    s1 = next(iter(asaas.subs))
    asaas.list_down = False
    asaas.unlisted.add(s1)
    client.post(f"{API}/subscriptions", json=body, headers=h)
    asaas.unlisted.discard(s1)
    _age_sub_events(u.id)
    # o cliente pagou a cobrança da órfã: o webhook chega como assinatura desconhecida e marca o registro
    paid = next(k for k, v in asaas.payments.items() if v.get("subscription") == s1)
    asaas.payments[paid]["status"] = "RECEIVED"
    assert _wh(client, "PAYMENT_RECEIVED", paid).json()["status"] == "orphan_suspected"
    _age_sub_events(u.id)
    out = _reconcile()["subscriptions"]
    assert out["orphans_canceled"] == 0 and out.get("orphans_review") == 1
    assert not [c for c in asaas.calls if c[0] == "DELETE"]
    with SessionLocal() as db:
        assert db.query(AdminAuditLog).filter_by(action="subscription.orphan_review").count() == 1
    _age_sub_events(u.id)
    _reconcile()
    with SessionLocal() as db:
        assert db.query(AdminAuditLog).filter_by(action="subscription.orphan_review").count() == 1  # sem ruído


def test_unconfirmed_cancel_retries_then_goes_to_review_and_never_touches_registered(client, asaas):
    u, h = make_user()
    asaas.list_down = True
    asaas.lose.add("/subscriptions")
    body = {"plan_id": "creator", "billing_cycle": "monthly", "method": "pix", "cpf_cnpj": CPF}
    client.post(f"{API}/subscriptions", json=body, headers=h)
    s1 = next(iter(asaas.subs))
    asaas.list_down = False
    asaas.unlisted.add(s1)
    client.post(f"{API}/subscriptions", json=body, headers=h)
    s2 = _sub_of(u.id).provider_subscription_id
    asaas.unlisted.discard(s1)
    asaas.sticky.add(s1)  # DELETE "dá certo" mas a assinatura segue ativa
    results = []
    for _ in range(5):
        _age_sub_events(u.id)
        results.append(_reconcile()["subscriptions"])
    assert sum(r.get("cancel_unconfirmed", 0) for r in results) == 3
    assert sum(r.get("orphans_review", 0) for r in results) >= 1
    assert not [c for c in asaas.calls if c[0] == "DELETE" and c[1].endswith(s2)]
    assert any(e["kind"] == "needs_review" and s1 in e["ids"] for e in _sub_of(u.id).events)


# ---------- FASE 1A: P16 (cobrança recuperada segue na reconciliação) e P12 (erro inesperado não derruba a rodada)

def test_recovered_charge_paid_later_with_lost_webhook_is_credited_once(client, asaas):
    u, h = make_user(subscriber=True)
    asaas.lose.add("/payments")
    asaas.list_down = True  # resposta perdida e busca fora do ar: o pagamento fica rejected (criação incerta)
    client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF},
                headers={**h, "Idempotency-Key": "p16"})
    asaas.list_down = False
    pay_id = next(iter(asaas.payments))
    _age(Payment, user_id=u.id, idempotency_key="p16")
    assert _reconcile()["payments"]["recovered"] == 1  # cobrança ainda PENDING no Asaas
    with SessionLocal() as db:
        p = db.query(Payment).filter_by(user_id=u.id, idempotency_key="p16").one()
        assert p.status == "pending" and p.provider_payment_id == pay_id
        assert any(e["kind"] == "reopened" for e in p.events)
    assert _balance(client, h) == 0
    asaas.payments[pay_id]["status"] = "RECEIVED"  # pago depois; o webhook se perdeu
    _age(Payment, user_id=u.id, idempotency_key="p16")
    _reconcile()
    _age(Payment, user_id=u.id, idempotency_key="p16")
    _reconcile()
    _wh(client, "PAYMENT_RECEIVED", pay_id)  # webhook atrasado: idempotente
    assert _balance(client, h) == 100 and _posts(asaas, "/payments") == 1


def test_recovered_charge_already_overdue_stays_rejected_without_credits(client, asaas):
    u, h = make_user(subscriber=True)
    asaas.lose.add("/payments")
    asaas.list_down = True
    client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF},
                headers={**h, "Idempotency-Key": "p16b"})
    asaas.list_down = False
    pay_id = next(iter(asaas.payments))
    asaas.payments[pay_id]["status"] = "OVERDUE"
    _age(Payment, user_id=u.id, idempotency_key="p16b")
    _reconcile()
    with SessionLocal() as db:
        p = db.query(Payment).filter_by(user_id=u.id, idempotency_key="p16b").one()
        assert p.status == "rejected" and p.provider_payment_id == pay_id
    assert _balance(client, h) == 0


def test_unexpected_error_in_one_payment_does_not_stop_the_round(client, asaas, monkeypatch):
    from app.services import payments

    u, h = make_user(subscriber=True)
    ids = []
    for key in ("p12a", "p12b"):
        r = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix", "cpf_cnpj": CPF},
                        headers={**h, "Idempotency-Key": key}).json()
        ids.append(r["id"])
        _age(Payment, id=uuid.UUID(r["id"]))
    for k, v in asaas.payments.items():
        if v.get("externalReference") == ids[1]:
            v["status"] = "CONFIRMED"
    original = payments.refresh_from_provider

    def flaky(db, p, source="poll"):
        if str(p.id) == ids[0]:
            raise RuntimeError("erro inesperado com access_token=$aact_hmlg_SEGREDO")
        return original(db, p, source)

    monkeypatch.setattr(payments, "refresh_from_provider", flaky)
    out = _reconcile()
    assert out["payments"]["errors"] == 1 and out["payments"]["updated"] == 1 and "subscriptions" in out
    assert _balance(client, h) == 100  # o segundo pagamento foi aplicado apesar do erro no primeiro


def test_failed_stage_does_not_skip_the_other_and_run_is_failed(client, asaas, monkeypatch):
    import time

    from app.models import BillingRun
    from app.services import billing_monitor, payments, subscriptions

    def boom(db, **_):
        raise RuntimeError("falha com token=abc123")

    calls = []
    monkeypatch.setattr(payments, "reconcile", boom)
    monkeypatch.setattr(subscriptions, "reconcile", lambda db, **_: calls.append(1) or {"checked": 2, "errors": 0})
    out = _reconcile()
    assert calls and out["payments"]["failed"] and out["subscriptions"]["checked"] == 2
    assert "abc123" not in out["payments"]["error"]
    billing_monitor.run_started("p12-stage")
    billing_monitor.run_finished("p12-stage", time.monotonic(), out=out)
    with SessionLocal() as db:
        run = db.get(BillingRun, "p12-stage")
        assert run.status == "failed" and "payments" in run.reason and "abc123" not in run.reason
