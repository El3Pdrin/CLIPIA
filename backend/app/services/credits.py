"""Carteira de créditos: reserva → confirmação (captura) → reembolso, com lotes por origem/validade.

Garantias:
- saldo inteiro nunca negativo (UPDATE condicional + CHECK constraint);
- ledger imutável, um lançamento por chave de idempotência (UNIQUE);
- um job tem no máximo uma reserva (UNIQUE job_id), uma captura e um reembolso
  (transições de status condicionais + chaves job:{id}:capture / job:{id}:refund);
- a soma de `remaining` dos lotes é sempre igual ao saldo disponível (`balance`).

Ordem de consumo: primeiro os lotes com vencimento mais próximo; lotes sem vencimento por último
(entre eles, os mais antigos primeiro).

As funções fazem flush mas NÃO commit: o chamador controla a transação.
"""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from app.core.errors import Conflict, InsufficientCredits
from app.models import CreditLot, CreditReservation, CreditTransaction, CreditWallet, utcnow

# tipo de lançamento → origem do lote criado
SOURCE_OF_TYPE = {"purchase": "addon", "subscription": "subscription", "welcome": "welcome", "admin_adjust": "admin",
                  "refund": "refund", "release": "refund"}


def ensure_wallet(db: Session, user_id: uuid.UUID) -> CreditWallet:
    w = db.scalar(select(CreditWallet).where(CreditWallet.user_id == user_id))
    if not w:
        w = CreditWallet(user_id=user_id, balance=0, reserved=0)
        db.add(w)
        db.flush()
    return w


def get_wallet(db: Session, user_id: uuid.UUID) -> CreditWallet:
    return ensure_wallet(db, user_id)


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt and dt.tzinfo is None else dt


def _existing(db: Session, key: str) -> CreditTransaction | None:
    return db.scalar(select(CreditTransaction).where(CreditTransaction.idempotency_key == key))


def _move(db: Session, user_id: uuid.UUID, d_balance: int, d_reserved: int, require_balance: int = 0, require_reserved: int = 0):
    """Atualização atômica e condicional da carteira. Retorna (wallet_id, balance, reserved) ou None."""
    db.flush()  # preserva alterações pendentes de outros objetos
    stmt = (
        update(CreditWallet)
        .where(
            CreditWallet.user_id == user_id,
            CreditWallet.balance >= require_balance,
            CreditWallet.reserved >= require_reserved,
        )
        .values(
            balance=CreditWallet.balance + d_balance,
            reserved=CreditWallet.reserved + d_reserved,
            updated_at=utcnow(),
        )
        .returning(CreditWallet.id, CreditWallet.balance, CreditWallet.reserved)
    )
    row = db.execute(stmt).first()
    for obj in list(db.identity_map.values()):
        if isinstance(obj, CreditWallet | CreditLot):
            db.expire(obj)
    return row


def _ledger(db: Session, *, user_id, row, type_, amount, key, description, **refs) -> CreditTransaction:
    tx = CreditTransaction(
        wallet_id=row[0],
        user_id=user_id,
        type=type_,
        amount=amount,
        balance_after=row[1],
        reserved_after=row[2],
        idempotency_key=key,
        description=description[:300],
        **refs,
    )
    db.add(tx)
    db.flush()
    return tx


# ---------------------------------------------------------------- lotes

def _new_lot(db: Session, *, user_id, wallet_id, source: str, amount: int, expires_at=None, payment_id=None,
             subscription_id=None, cycle_key=None) -> CreditLot:
    lot = CreditLot(user_id=user_id, wallet_id=wallet_id, source=source, amount=amount, remaining=amount,
                    expires_at=expires_at, payment_id=payment_id, subscription_id=subscription_id, cycle_key=cycle_key)
    db.add(lot)
    db.flush()
    return lot


def _take(db: Session, user_id, amount: int, prefer_payment_id=None) -> list[dict]:
    """Retira `amount` dos lotes (já garantido pelo UPDATE condicional da carteira). Retorna as alocações."""
    order = [case((CreditLot.expires_at.is_(None), 1), else_=0), CreditLot.expires_at, CreditLot.created_at, CreditLot.id]
    if prefer_payment_id is not None:
        order.insert(0, case((CreditLot.payment_id == prefer_payment_id, 0), else_=1))
    lots = db.scalars(select(CreditLot).where(CreditLot.user_id == user_id, CreditLot.remaining > 0)
                      .order_by(*order).with_for_update()).all()
    left, out = amount, []
    for lot in lots:
        if left <= 0:
            break
        part = min(left, lot.remaining)
        r = db.execute(update(CreditLot).where(CreditLot.id == lot.id, CreditLot.remaining >= part)
                       .values(remaining=CreditLot.remaining - part))
        if r.rowcount != 1:  # pragma: no cover - concorrência já serializada pela carteira
            raise Conflict("Saldo em atualização. Tente novamente.")
        out.append({"lot_id": str(lot.id), "amount": part})
        left -= part
    if left > 0:
        # Saldo sem lote correspondente (não deveria ocorrer): mantém a operação consistente com a carteira.
        out.append({"lot_id": None, "amount": left})
    for obj in list(db.identity_map.values()):
        if isinstance(obj, CreditLot):
            db.expire(obj)
    return out


def _give_back(db: Session, *, user_id, wallet_id, allocations: list[dict] | None, amount: int) -> list[dict]:
    """Devolve `amount` aos lotes de origem (do último alocado para o primeiro). Retorna as alocações restantes.
    Lote já vencido ou desconhecido → novo lote de reembolso sem validade."""
    now = utcnow()
    allocs = [dict(a) for a in (allocations or [])]
    left, orphan = amount, 0
    for a in reversed(allocs):
        if left <= 0:
            break
        part = min(left, a["amount"])
        if part <= 0:
            continue
        lot = db.get(CreditLot, uuid.UUID(a["lot_id"])) if a.get("lot_id") else None
        if lot is not None and not (_aware(lot.expires_at) and _aware(lot.expires_at) <= now):
            db.execute(update(CreditLot).where(CreditLot.id == lot.id).values(remaining=CreditLot.remaining + part))
        else:
            orphan += part
        a["amount"] -= part
        left -= part
    orphan += max(left, 0)
    if orphan:
        _new_lot(db, user_id=user_id, wallet_id=wallet_id, source="refund", amount=orphan)
    for obj in list(db.identity_map.values()):
        if isinstance(obj, CreditLot):
            db.expire(obj)
    return [a for a in allocs if a["amount"] > 0]


# ---------------------------------------------------------------- operações

def add_credits(db: Session, *, user_id, amount: int, key: str, type_: str, description: str, source: str | None = None,
                expires_at: datetime | None = None, subscription_id=None, cycle_key: str | None = None, **refs) -> CreditTransaction:
    """Crédito idempotente (compra, assinatura, boas-vindas, ajuste positivo). Cria um lote com a origem."""
    if amount <= 0:
        raise ValueError("amount deve ser positivo")
    if (tx := _existing(db, key)) is not None:
        return tx
    ensure_wallet(db, user_id)
    row = _move(db, user_id, amount, 0)
    _new_lot(db, user_id=user_id, wallet_id=row[0], source=source or SOURCE_OF_TYPE.get(type_, "admin"), amount=amount,
             expires_at=expires_at, payment_id=refs.get("payment_id"), subscription_id=subscription_id, cycle_key=cycle_key)
    return _ledger(db, user_id=user_id, row=row, type_=type_, amount=amount, key=key, description=description, **refs)


def debit_credits(db: Session, *, user_id, amount: int, key: str, type_: str, description: str, allow_partial=False,
                  prefer_payment_id=None, **refs):
    """Débito direto idempotente (ajuste admin negativo, estorno). Nunca deixa saldo negativo."""
    if amount <= 0:
        raise ValueError("amount deve ser positivo")
    if (tx := _existing(db, key)) is not None:
        return tx
    w = ensure_wallet(db, user_id)
    if allow_partial:
        amount = min(amount, w.balance)
        if amount == 0:
            return None
    row = _move(db, user_id, -amount, 0, require_balance=amount)
    if row is None:
        raise InsufficientCredits("Saldo insuficiente para o débito")
    _take(db, user_id, amount, prefer_payment_id=prefer_payment_id)
    return _ledger(db, user_id=user_id, row=row, type_=type_, amount=-amount, key=key, description=description, **refs)


def reserve(db: Session, *, user_id, job_id, amount: int, description: str) -> CreditReservation:
    existing = db.scalar(select(CreditReservation).where(CreditReservation.job_id == job_id))
    if existing:
        return existing
    w = ensure_wallet(db, user_id)
    row = _move(db, user_id, -amount, amount, require_balance=amount)
    if row is None:
        db.refresh(w)
        raise InsufficientCredits("Saldo insuficiente. Compre créditos para continuar.", required=amount, balance=w.balance)
    allocations = _take(db, user_id, amount)
    res = CreditReservation(wallet_id=row[0], user_id=user_id, job_id=job_id, amount=amount, status="reserved",
                            allocations=allocations)
    db.add(res)
    db.flush()
    _ledger(
        db, user_id=user_id, row=row, type_="reserve", amount=-amount, key=f"job:{job_id}:reserve",
        description=f"Reserva: {description}", job_id=job_id, reservation_id=res.id,
    )
    return res


def _transition(db: Session, res_id, from_: tuple[str, ...], to: str) -> bool:
    r = db.execute(
        update(CreditReservation)
        .where(CreditReservation.id == res_id, CreditReservation.status.in_(from_))
        .values(status=to, resolved_at=utcnow())
    )
    return r.rowcount == 1


def capture(db: Session, *, job_id, final_amount: int | None = None) -> bool:
    """Confirma o débito de um job. Com `final_amount` menor que o reservado, devolve a diferença
    (custo real menor que o orçamento). Nunca cobra além do reservado. Retorna False se já resolvido."""
    res = db.scalar(select(CreditReservation).where(CreditReservation.job_id == job_id).execution_options(populate_existing=True))
    if not res or not _transition(db, res.id, ("reserved",), "confirmed"):
        return False
    final = res.amount if final_amount is None else max(0, min(int(final_amount), res.amount))
    diff = res.amount - final
    row = _move(db, res.user_id, diff, -res.amount, require_reserved=res.amount)
    if row is None:  # pragma: no cover - invariante
        raise Conflict("Reserva inconsistente")
    res.captured_amount = final
    if diff:
        res.allocations = _give_back(db, user_id=res.user_id, wallet_id=row[0], allocations=res.allocations, amount=diff)
    _ledger(
        db, user_id=res.user_id, row=row, type_="capture", amount=0, key=f"job:{job_id}:capture",
        description=f"Débito confirmado ({final} créditos)", job_id=job_id, reservation_id=res.id,
    )
    if diff:
        _ledger(
            db, user_id=res.user_id, row=row, type_="release", amount=diff, key=f"job:{job_id}:release",
            description=f"Diferença devolvida: custo real menor que o orçamento ({diff} créditos)", job_id=job_id,
            reservation_id=res.id,
        )
    db.flush()
    return True


def refund(db: Session, *, job_id, reason: str) -> bool:
    """Reembolso 100% do valor cobrado de um job (reservado ou capturado). Idempotente: no máximo 1 reembolso."""
    res = db.scalar(select(CreditReservation).where(CreditReservation.job_id == job_id).execution_options(populate_existing=True))
    if not res:
        return False
    was = res.status
    if was not in ("reserved", "confirmed") or not _transition(db, res.id, (was,), "refunded"):
        return False
    if was == "reserved":
        amount = res.amount
        row = _move(db, res.user_id, amount, -amount, require_reserved=amount)
    else:
        amount = res.captured_amount if res.captured_amount is not None else res.amount
        if amount <= 0:
            return True
        row = _move(db, res.user_id, amount, 0)
    res.allocations = _give_back(db, user_id=res.user_id, wallet_id=row[0], allocations=res.allocations, amount=amount)
    _ledger(
        db, user_id=res.user_id, row=row, type_="refund", amount=amount, key=f"job:{job_id}:refund",
        description=f"Reembolso: {reason}", job_id=job_id, reservation_id=res.id,
    )
    db.flush()
    return True


def expire_lots(db: Session, user_id=None) -> int:
    """Remove o saldo restante de lotes vencidos (lançamento 'expire'). Retorna créditos expirados."""
    now = utcnow()
    q = select(CreditLot).where(CreditLot.remaining > 0, CreditLot.expires_at.is_not(None), CreditLot.expires_at <= now)
    if user_id is not None:
        q = q.where(CreditLot.user_id == user_id)
    total = 0
    for lot in db.scalars(q.with_for_update()).all():
        amt = lot.remaining
        lot_id, uid = lot.id, lot.user_id
        row = _move(db, uid, -amt, 0, require_balance=amt)
        if row is None:  # pragma: no cover - invariante (saldo = soma dos lotes)
            continue
        db.execute(update(CreditLot).where(CreditLot.id == lot_id).values(remaining=0))
        _ledger(db, user_id=uid, row=row, type_="expire", amount=-amt, key=f"lot:{lot_id}:expire",
                description=f"Créditos vencidos ({amt})")
        total += amt
    return total


def set_lots_expiry(db: Session, *, subscription_id, expires_at: datetime) -> int:
    """Define validade para os lotes de assinatura ainda sem vencimento (política pós-cancelamento)."""
    r = db.execute(update(CreditLot).where(CreditLot.subscription_id == subscription_id, CreditLot.source == "subscription",
                                           CreditLot.remaining > 0, CreditLot.expires_at.is_(None))
                   .values(expires_at=expires_at))
    return r.rowcount


def breakdown(db: Session, user_id) -> dict:
    """Saldo por origem (somente leitura)."""
    rows = db.execute(select(CreditLot.source, func.coalesce(func.sum(CreditLot.remaining), 0))
                      .where(CreditLot.user_id == user_id, CreditLot.remaining > 0).group_by(CreditLot.source)).all()
    by = {s: int(v) for s, v in rows}
    nxt = db.execute(select(CreditLot.expires_at, func.sum(CreditLot.remaining))
                     .where(CreditLot.user_id == user_id, CreditLot.remaining > 0, CreditLot.expires_at.is_not(None))
                     .group_by(CreditLot.expires_at).order_by(CreditLot.expires_at).limit(1)).first()
    return {
        "subscription": by.get("subscription", 0),
        "addon": by.get("addon", 0),
        "welcome": by.get("welcome", 0),
        "other": by.get("admin", 0) + by.get("refund", 0) + by.get("legacy", 0),
        "next_expiration": ({"at": _aware(nxt[0]).isoformat(), "credits": int(nxt[1])} if nxt else None),
    }


def days_from_now(days: int) -> datetime | None:
    return utcnow() + timedelta(days=days) if days and days > 0 else None
