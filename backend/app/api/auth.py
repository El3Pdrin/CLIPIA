import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import current_user
from app.core.ratelimit import limiter
from app.core.security import create_access_token, hash_password, hash_token, new_reset_token, verify_password
from app.models import CreditTransaction, Notification, User, UserProfile, utcnow
from app.schemas import AuthOut, ChangePasswordIn, ForgotIn, LoginIn, MeOut, ProfileUpdateIn, RegisterIn, ResetIn
from app.services import credits, pricing

router = APIRouter(tags=["auth"])
log = logging.getLogger("auth")
_DUMMY_HASH = hash_password("dummy-password-1")


def me_out(db: Session, user: User) -> MeOut:
    w = credits.get_wallet(db, user.id)
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None)))
    return MeOut.model_validate({**{c: getattr(user, c) for c in ("id", "email", "role", "is_blocked", "created_at")},
                                 "profile": user.profile, "balance": w.balance, "reserved": w.reserved, "unread_notifications": unread or 0})


def _set_cookie(resp: Response, token: str) -> None:
    s = get_settings()
    resp.set_cookie("access_token", token, httponly=True, secure=s.COOKIE_SECURE, samesite="lax",
                    max_age=s.ACCESS_TOKEN_MINUTES * 60, domain=s.COOKIE_DOMAIN, path="/")


@router.post("/auth/register", response_model=AuthOut, status_code=201, dependencies=[Depends(limiter("register", auth=True))])
def register(data: RegisterIn, response: Response, db: Session = Depends(get_db)):
    email = data.email.lower().strip()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "E-mail já cadastrado")
    user = User(email=email, password_hash=hash_password(data.password), role="user", terms_accepted_at=utcnow())
    user.profile = UserProfile(name=data.name.strip())
    db.add(user)
    try:
        db.flush()
        credits.ensure_wallet(db, user.id)
        _grant_welcome(db, user)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "E-mail já cadastrado") from None
    token = create_access_token(str(user.id), user.role, user.token_version)
    _set_cookie(response, token)
    return AuthOut(user=me_out(db, user), access_token=token)


GMAIL_DOMAINS = {"gmail.com", "googlemail.com"}


def bonus_identity(email: str) -> str:
    """Identidade do e-mail para bônus: ignora '+apelido' e, no Gmail, os pontos (mesma caixa de entrada)."""
    local, _, domain = email.lower().strip().partition("@")
    local = local.split("+", 1)[0]
    if domain in GMAIL_DOMAINS:
        local, domain = local.replace(".", ""), "gmail.com"
    return f"{local}@{domain}"


def _grant_welcome(db: Session, user: User) -> None:
    """Créditos de boas-vindas: uma única vez por caixa de e-mail (a chave sobrevive à exclusão/recriação da conta)."""
    amount = pricing.value("WELCOME_CREDITS")
    if amount <= 0:
        return
    legacy = f"welcome:{hash_token(user.email)[:40]}"  # chave antiga (e-mail literal): continua valendo
    if db.scalar(select(CreditTransaction.id).where(CreditTransaction.idempotency_key == legacy)):
        return
    key = f"welcome:{hash_token(bonus_identity(user.email))[:40]}"
    credits.add_credits(db, user_id=user.id, amount=amount, key=key, type_="welcome", source="welcome",
                        expires_at=credits.days_from_now(pricing.value("WELCOME_CREDITS_VALID_DAYS")),
                        description=f"Créditos de boas-vindas ({amount})")


@router.post("/auth/login", response_model=AuthOut, dependencies=[Depends(limiter("login", auth=True))])
def login(data: LoginIn, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email.lower().strip()))
    if not user:
        verify_password(data.password, _DUMMY_HASH)  # tempo constante
        raise HTTPException(401, "E-mail ou senha incorretos")
    if not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "E-mail ou senha incorretos")
    if user.is_blocked:
        raise HTTPException(403, "Conta bloqueada. Entre em contato com o suporte.")
    user.last_login_at = utcnow()
    db.commit()
    token = create_access_token(str(user.id), user.role, user.token_version)
    _set_cookie(response, token)
    return AuthOut(user=me_out(db, user), access_token=token)


@router.post("/auth/logout", status_code=204)
def logout(response: Response):
    s = get_settings()
    response.delete_cookie("access_token", path="/", domain=s.COOKIE_DOMAIN)
    response.status_code = 204
    return response


@router.get("/auth/me", response_model=MeOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not user.profile.username:
        from app.services.community import ensure_username

        ensure_username(db, user.profile)
        db.commit()
    return me_out(db, user)


@router.post("/auth/password/forgot", status_code=202, dependencies=[Depends(limiter("forgot", auth=True))])
def forgot(data: ForgotIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email.lower().strip()))
    if user and not user.is_blocked:
        raw, hashed = new_reset_token()
        user.reset_token_hash, user.reset_token_expires_at = hashed, utcnow() + timedelta(hours=1)
        db.commit()
        link = f"{get_settings().FRONTEND_URL}/redefinir-senha?token={raw}"
        # Envio de e-mail: integrar provedor SMTP/transacional. Em desenvolvimento o link vai para o log.
        if get_settings().ENV != "production":
            log.warning("Link de redefinição (dev): %s", link)
    return {"detail": "Se o e-mail existir, enviaremos instruções."}


@router.post("/auth/password/reset", status_code=204, dependencies=[Depends(limiter("reset", auth=True))])
def reset(data: ResetIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.reset_token_hash == hash_token(data.token)))
    exp = user.reset_token_expires_at if user else None
    if exp is not None and exp.tzinfo is None:
        from datetime import UTC

        exp = exp.replace(tzinfo=UTC)
    if not user or not exp or exp < utcnow():
        raise HTTPException(400, "Link inválido ou expirado")
    user.password_hash = hash_password(data.new_password)
    user.reset_token_hash = user.reset_token_expires_at = None
    user.token_version += 1
    db.commit()
    return Response(status_code=204)


@router.patch("/users/me", response_model=MeOut, tags=["users"])
def update_me(data: ProfileUpdateIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.services import community

    values = data.model_dump(exclude_none=True)
    if "username" in values:
        values["username"] = community.validate_username(db, user.profile, values["username"])
    if "bio" in values:
        values["bio"] = community.clean_text(values["bio"], 300) or None
    for k, v in values.items():
        setattr(user.profile, k, v)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Este nome de usuário já está em uso") from None
    return me_out(db, user)


@router.post("/users/me/password", status_code=204, tags=["users"])
def change_password(data: ChangePasswordIn, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Senha atual incorreta")
    user.password_hash = hash_password(data.new_password)
    user.token_version += 1
    db.commit()
    _set_cookie(response, create_access_token(str(user.id), user.role, user.token_version))
    response.status_code = 204
    return response
