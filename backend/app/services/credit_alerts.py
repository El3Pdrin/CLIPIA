"""Alertas de consumo de créditos (20%, 10% e 0% dos créditos de referência do plano no ciclo).

Regras:
- Só para assinaturas ativas (ou com pagamento pendente) com créditos mensais: sem plano, sem alertas.
- Referência = créditos mensais do plano vigente; o saldo acumulado pode passar de 100% (sem alerta).
- Ciclo = última liberação de créditos de assinatura (renovação mensal ou mês do plano anual).
  Nova liberação → novo ciclo → os alertas podem voltar a ser enviados.
- Saldo avaliado = disponível + reservado: créditos reservados por uma geração em andamento ainda não
  foram consumidos (podem ser devolvidos), então não provocam alerta. Só o consumo confirmado conta.
- Cada nível é enviado no máximo uma vez por ciclo (dedupe_key único por usuário no banco); depois de um
  nível mais grave, os mais leves não são enviados no mesmo ciclo (saldo que sobe e cai não repete aviso).
- Somente leitura de créditos: nunca altera saldo, lotes ou cobranças.
"""
import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CreditReservation, CreditTransaction, Notification, Subscription
from app.services import credits
from app.services.notifications import notify

log = logging.getLogger("credit_alerts")

KIND = "credits_low"
LEVELS = (0, 10, 20)  # do mais grave para o mais leve
MESSAGES = {
    20: ("Seus créditos estão acabando!",
         "Você já utilizou boa parte do seu saldo. Aproveite para planejar suas próximas criações."),
    10: ("Atenção! Você está com poucos créditos disponíveis.",
         "Compre um pacote extra para continuar criando sem interrupções."),
    0: ("Seus créditos acabaram!",
        "Você pode comprar créditos adicionais agora ou aguardar a próxima renovação do seu plano."),
}
LINK = "/app/creditos#pacotes"
# Uso das ferramentas = reservas de geração; devoluções = diferença liberada na captura e reembolsos de job.
_RETURN_TYPES = ("release", "refund")


def _sub(db: Session, user_id) -> Subscription | None:
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user_id))
    if not sub or sub.status not in ("active", "past_due") or not sub.monthly_credits or sub.monthly_credits <= 0:
        return None
    return sub


def _cycle(db: Session, user_id, sub: Subscription) -> tuple[str, object]:
    tx = db.scalar(select(CreditTransaction).where(CreditTransaction.user_id == user_id,
                                                   CreditTransaction.type == "subscription")
                   .order_by(CreditTransaction.created_at.desc(), CreditTransaction.id.desc()).limit(1))
    if tx is not None:
        return tx.idempotency_key, tx.created_at
    return f"sub:{sub.id}:{sub.started_at.isoformat() if sub.started_at else 'start'}", sub.started_at


def _consumed(db: Session, user_id, since) -> int:
    """Consumo confirmado no ciclo: reservas de geração − devoluções − reservas ainda em andamento."""
    q = select(CreditTransaction.type, func.coalesce(func.sum(CreditTransaction.amount), 0)).where(
        CreditTransaction.user_id == user_id)
    if since is not None:
        q = q.where(CreditTransaction.created_at >= since)
    used = 0
    for type_, total in db.execute(q.group_by(CreditTransaction.type)).all():
        if type_ == "reserve" or type_ in _RETURN_TYPES:
            used -= int(total)
    rq = select(func.coalesce(func.sum(CreditReservation.amount), 0)).where(
        CreditReservation.user_id == user_id, CreditReservation.status == "reserved")
    if since is not None:
        rq = rq.where(CreditReservation.created_at >= since)
    in_flight = int(db.scalar(rq) or 0)
    return max(0, used - in_flight)


def level_for(effective: int, reference: int) -> int | None:
    """Nível de alerta para o saldo efetivo (inteiro, sem arredondamento: 20% de 120 = 24)."""
    if reference <= 0:
        return None
    if effective <= 0:
        return 0
    for lvl in (10, 20):
        if effective * 100 <= reference * lvl:
            return lvl
    return None


def _sent(db: Session, user_id, cycle_key: str) -> list[int]:
    keys = {f"{KIND}:{cycle_key}:{lvl}": lvl for lvl in LEVELS}
    rows = db.scalars(select(Notification.dedupe_key).where(Notification.user_id == user_id,
                                                            Notification.dedupe_key.in_(list(keys)))).all()
    return sorted(keys[k] for k in rows)


def usage(db: Session, user_id) -> dict | None:
    """Uso do ciclo atual (somente leitura). None quando o usuário não tem plano com créditos mensais."""
    sub = _sub(db, user_id)
    if sub is None:
        return None
    from app.services import subscriptions  # evita import circular

    w = credits.get_wallet(db, user_id)
    reference = int(sub.monthly_credits)
    cycle_key, since = _cycle(db, user_id, sub)
    consumed = _consumed(db, user_id, since)
    effective = w.balance + w.reserved
    nxt = subscriptions.next_grant(db, sub)
    return {
        "reference": reference,
        "available": w.balance,
        "reserved": w.reserved,
        "consumed": consumed,
        "consumed_percent": min(100, round(consumed * 100 / reference)),
        "remaining_percent": round(w.balance * 100 / reference),
        "level": level_for(effective, reference),
        "alerts_sent": _sent(db, user_id, cycle_key),
        "cycle_started_at": credits._aware(since).isoformat() if since else None,
        "next_renewal": nxt["at"] if nxt else None,
    }


def check(db: Session, user_id) -> int | None:
    """Envia o alerta do nível atingido, uma única vez por ciclo. Não faz commit. Retorna o nível enviado."""
    sub = _sub(db, user_id)
    if sub is None:
        return None
    w = credits.get_wallet(db, user_id)
    lvl = level_for(w.balance + w.reserved, int(sub.monthly_credits))
    if lvl is None:
        return None
    cycle_key, _ = _cycle(db, user_id, sub)
    if any(s <= lvl for s in _sent(db, user_id, cycle_key)):
        return None  # este nível (ou um mais grave) já foi avisado neste ciclo
    title, body = MESSAGES[lvl]
    notify(db, user_id, KIND, title, body, LINK, dedupe_key=f"{KIND}:{cycle_key}:{lvl}")
    return lvl


def safe_check(db: Session, user_id) -> None:
    """Versão para pontos críticos (fim de geração): um erro aqui nunca afeta o fluxo principal."""
    try:
        with db.begin_nested():
            check(db, user_id)
    except Exception:  # pragma: no cover - defensivo
        log.exception("Falha ao avaliar alerta de créditos")
