import uuid

import jwt
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import decode_access_token
from app.models import User


def _token(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get("access_token")


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = _token(request)
    if not token:
        raise HTTPException(401, "Não autenticado")
    try:
        payload = decode_access_token(token)
        user = db.get(User, uuid.UUID(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(401, "Sessão inválida ou expirada") from None
    if not user or payload.get("tv") != user.token_version:
        raise HTTPException(401, "Sessão inválida ou expirada")
    if user.is_blocked:
        raise HTTPException(403, "Conta bloqueada. Entre em contato com o suporte.")
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Acesso restrito a administradores")
    return user


def idempotency_key(idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> str:
    if idempotency_key is not None and not (1 <= len(idempotency_key) <= 100):
        raise HTTPException(400, "Idempotency-Key inválida")
    return idempotency_key or str(uuid.uuid4())


def require_tool(tool: str):
    """Dependência: exige a ferramenta no plano (e pagamento em dia). Somente quando PLAN_ACCESS_ENFORCED=1."""

    def _dep(user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
        from app.services import entitlements

        entitlements.check(db, user, tool)
        return user

    return _dep
