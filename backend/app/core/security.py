import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import get_settings

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def create_access_token(user_id: str, role: str, token_version: int) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "role": role,
        "tv": token_version,
        "iat": now,
        "exp": now + timedelta(minutes=s.ACCESS_TOKEN_MINUTES),
    }
    return jwt.encode(payload, s.SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, get_settings().SECRET_KEY, algorithms=[ALGORITHM])


def _email_key() -> str:
    return sign("verify-email")  # chave própria: este token nunca vale como sessão (nem o contrário)


def create_email_token(user_id: str, email: str) -> str:
    payload = {"sub": user_id, "email": email, "exp": datetime.now(UTC) + timedelta(hours=48)}
    return jwt.encode(payload, _email_key(), algorithm=ALGORITHM)


def decode_email_token(token: str) -> dict:
    return jwt.decode(token, _email_key(), algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})


def new_reset_token() -> tuple[str, str]:
    """Retorna (token em claro para o e-mail, hash para o banco)."""
    raw = secrets.token_urlsafe(32)
    return raw, hashlib.sha256(raw.encode()).hexdigest()


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def sign(value: str) -> str:
    return hmac.new(get_settings().SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()
