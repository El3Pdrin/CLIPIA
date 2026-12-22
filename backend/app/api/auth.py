import logging
import uuid
from datetime import timedelta

import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import _token, current_user
from app.core.ratelimit import client_ip, hit, limiter
from app.core.security import (
    create_access_token,
    create_email_token,
    decode_access_token,
    decode_email_token,
    hash_password,
    hash_token,
    new_reset_token,
    verify_password,
)
from app.models import CreditTransaction, Notification, User, UserOnboarding, UserProfile, utcnow
from app.schemas import (
    AuthOut,
    ChangePasswordIn,
    ForgotIn,
    LoginIn,
    MeOut,
    OnboardingCompleteIn,
    OnboardingOut,
    OnboardingSaveIn,
    ProfileUpdateIn,
    PromoCodeIn,
    RegisterIn,
    ResetIn,
    VerifyEmailIn,
)
from app.services import credits, mailer, onboarding, pricing

router = APIRouter(tags=["auth"])
log = logging.getLogger("auth")
_DUMMY_HASH = hash_password("dummy-password-1")
# Mesma mensagem para e-mail novo ou existente: o cadastro não confirma quem tem conta além do status.
DUPLICATE_EMAIL = "Não foi possível criar a conta com este e-mail. Se ele já é seu, entre ou recupere a senha."
REGISTER_PER_IP_HOUR = 20
PASSWORD_CHANGE_PER_HOUR = 5


def me_out(db: Session, user: User) -> MeOut:
    w = credits.get_wallet(db, user.id)
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None)))
    return MeOut.model_validate({**{c: getattr(user, c) for c in ("id", "email", "role", "is_blocked", "created_at")},
                                 "profile": user.profile, "balance": w.balance, "reserved": w.reserved, "unread_notifications": unread or 0,
                                 "welcome_pending": welcome_pending(db, user),
                                 "onboarding_pending": onboarding.pending(db, user.id)})


def _set_cookie(resp: Response, token: str) -> None:
    s = get_settings()
    resp.set_cookie("access_token", token, httponly=True, secure=s.COOKIE_SECURE, samesite="lax",
                    max_age=s.ACCESS_TOKEN_MINUTES * 60, domain=s.COOKIE_DOMAIN, path="/")


@router.post("/auth/register", response_model=AuthOut, status_code=201, dependencies=[Depends(limiter("register", auth=True))])
def register(data: RegisterIn, request: Request, response: Response, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    if get_settings().RATE_LIMIT_ENABLED and not hit(f"register-hour:{client_ip(request)}", REGISTER_PER_IP_HOUR, 3600):
        raise HTTPException(429, "Muitos cadastros a partir desta rede. Tente novamente mais tarde.")
    email = data.email.lower().strip()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, DUPLICATE_EMAIL)
    user = User(email=email, password_hash=hash_password(data.password), role="user", terms_accepted_at=utcnow())
    user.profile = UserProfile(name=data.name.strip())
    db.add(user)
    try:
        db.flush()
        credits.ensure_wallet(db, user.id)
        db.add(UserOnboarding(user_id=user.id))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, DUPLICATE_EMAIL) from None
    if welcome_pending(db, user):
        _send_verification(tasks, user)
    _set_cookie(response, create_access_token(str(user.id), user.role, user.token_version))
    return AuthOut(user=me_out(db, user))


def _send_verification(tasks: BackgroundTasks, user: User) -> None:
    link = f"{get_settings().FRONTEND_URL}/confirmar-email?token={create_email_token(str(user.id), user.email)}"
    tasks.add_task(mailer.send, user.email, "Confirme seu e-mail na CLIPIA",
                   "Olá!\n\nConfirme seu e-mail para liberar seus créditos de boas-vindas na CLIPIA:\n\n"
                   f"{link}\n\nO link vale por 48 horas. Se você não criou esta conta, ignore este e-mail.\n")


@router.post("/auth/email/verify", dependencies=[Depends(limiter("verify-email", auth=True))])
def verify_email(data: VerifyEmailIn, db: Session = Depends(get_db)):
    """Confirma o e-mail e libera o bônus de boas-vindas (uma única vez; repetir o link não credita de novo)."""
    try:
        claims = decode_email_token(data.token)
        user = db.get(User, uuid.UUID(claims["sub"]))
    except (jwt.PyJWTError, ValueError):
        user = None
    if not user or user.is_blocked or user.email != claims.get("email"):
        raise HTTPException(400, "Link inválido ou expirado")
    granted = welcome_pending(db, user)
    _grant_welcome(db, user)
    db.commit()
    return {"credits_granted": granted}


@router.post("/auth/email/resend", status_code=202, dependencies=[Depends(limiter("resend-email", auth=True))])
def resend_email(tasks: BackgroundTasks, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = get_settings()
    if not welcome_pending(db, user):
        raise HTTPException(409, "Não há créditos de boas-vindas a liberar nesta conta")
    if s.ENV == "production" and not mailer.configured():
        raise HTTPException(503, "Envio de e-mail indisponível no momento")
    if s.RATE_LIMIT_ENABLED and not hit(f"resend-email-user:{user.id}", 3, 3600):
        raise HTTPException(429, "Limite de reenvios atingido. Tente novamente em uma hora.")
    _send_verification(tasks, user)
    return {"detail": "E-mail de confirmação enviado."}


GMAIL_DOMAINS = {"gmail.com", "googlemail.com"}


def bonus_identity(email: str) -> str:
    """Identidade do e-mail para bônus: ignora '+apelido' e, no Gmail, os pontos (mesma caixa de entrada)."""
    local, _, domain = email.lower().strip().partition("@")
    local = local.split("+", 1)[0]
    if domain in GMAIL_DOMAINS:
        local, domain = local.replace(".", ""), "gmail.com"
    return f"{local}@{domain}"


def _welcome_keys(user: User) -> tuple[str, str]:
    """(chave atual, chave antiga pelo e-mail literal — continua valendo)."""
    return f"welcome:{hash_token(bonus_identity(user.email))[:40]}", f"welcome:{hash_token(user.email)[:40]}"


def welcome_pending(db: Session, user: User) -> int:
    """Créditos de boas-vindas ainda não liberados para este e-mail (0 se já recebidos ou desativados)."""
    amount = pricing.value("WELCOME_CREDITS")
    if amount <= 0 or user.role != "user":
        return 0
    used = db.scalar(select(CreditTransaction.id).where(CreditTransaction.idempotency_key.in_(_welcome_keys(user))).limit(1))
    return 0 if used else amount


def _grant_welcome(db: Session, user: User) -> None:
    """Créditos de boas-vindas: uma única vez por caixa de e-mail (a chave sobrevive à exclusão/recriação da conta)."""
    amount = welcome_pending(db, user)
    if not amount:
        return
    key = _welcome_keys(user)[0]
    credits.add_credits(db, user_id=user.id, amount=amount, key=key, type_="welcome", source="welcome",
                        expires_at=credits.days_from_now(pricing.value("WELCOME_CREDITS_VALID_DAYS")),
                        description=f"Créditos de boas-vindas ({amount})")


@router.post("/auth/login", response_model=AuthOut, dependencies=[Depends(limiter("login", auth=True))])
def login(data: LoginIn, response: Response, db: Session = Depends(get_db)):
    email = data.email.lower().strip()
    s = get_settings()
    # Limite por conta, de qualquer IP: força bruta distribuída esbarra aqui mesmo trocando de endereço.
    if s.RATE_LIMIT_ENABLED and not hit(f"login-account:{hash_token(email)[:32]}", s.LOGIN_ACCOUNT_MAX_ATTEMPTS,
                                        s.LOGIN_ACCOUNT_WINDOW_SECONDS):
        raise HTTPException(429, "Muitas tentativas de login nesta conta. Aguarde alguns minutos e tente novamente.")
    user = db.scalar(select(User).where(User.email == email))
    if not user:
        verify_password(data.password, _DUMMY_HASH)  # tempo constante
        raise HTTPException(401, "E-mail ou senha incorretos")
    if not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "E-mail ou senha incorretos")
    if user.is_blocked:
        raise HTTPException(403, "Conta bloqueada. Entre em contato com o suporte.")
    user.last_login_at = utcnow()
    db.commit()
    _set_cookie(response, create_access_token(str(user.id), user.role, user.token_version))
    return AuthOut(user=me_out(db, user))


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """Encerra a sessão no servidor: o token deixa de valer (em todos os dispositivos), não só o cookie."""
    s = get_settings()
    token = _token(request)
    if token:
        try:
            payload = decode_access_token(token)
            user = db.get(User, uuid.UUID(payload["sub"]))
        except (jwt.PyJWTError, KeyError, ValueError):
            user = None
        if user and payload.get("tv") == user.token_version:
            user.token_version += 1
            db.commit()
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
def forgot(data: ForgotIn, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email.lower().strip()))
    if user and not user.is_blocked:
        raw, hashed = new_reset_token()
        user.reset_token_hash, user.reset_token_expires_at = hashed, utcnow() + timedelta(hours=1)
        db.commit()
        link = f"{get_settings().FRONTEND_URL}/redefinir-senha?token={raw}"
        # Em segundo plano: a resposta não muda (nem demora mais) quando o e-mail existe.
        tasks.add_task(mailer.send, user.email, "Redefinição de senha da CLIPIA",
                       "Olá!\n\nRecebemos um pedido para redefinir a senha da sua conta na CLIPIA. Para criar uma nova senha, acesse:\n\n"
                       f"{link}\n\nO link vale por 1 hora e só pode ser usado uma vez. "
                       "Se você não pediu a redefinição, ignore este e-mail: sua senha continua a mesma.\n")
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


@router.get("/users/me/username-available", tags=["users"], dependencies=[Depends(limiter("username-check"))])
def username_available(username: str = Query(max_length=60), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Consulta de disponibilidade com as mesmas regras da gravação (PATCH /users/me)."""
    from app.services import community

    try:
        return {"available": True, "username": community.validate_username(db, user.profile, username), "detail": None}
    except HTTPException as e:
        return {"available": False, "username": username, "detail": e.detail}


@router.get("/users/me/onboarding", response_model=OnboardingOut, tags=["users"])
def get_onboarding(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return onboarding.payload(onboarding.get(db, user.id), user)


@router.patch("/users/me/onboarding", response_model=OnboardingOut, tags=["users"])
def save_onboarding(data: OnboardingSaveIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return onboarding.payload(onboarding.save(db, user, data.step, data.answers), user)


@router.post("/users/me/onboarding/complete", response_model=OnboardingOut, tags=["users"])
def complete_onboarding(data: OnboardingCompleteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return onboarding.payload(onboarding.complete(db, user, data.accept_terms), user)


@router.post("/users/me/onboarding/promo", tags=["users"], dependencies=[Depends(limiter("promo-code", auth=True))])
def apply_promo(data: PromoCodeIn, user: User = Depends(current_user)):
    """A CLIPIA ainda não tem sistema promocional: nenhum código existe, então nenhum é aceito nem gera crédito."""
    raise HTTPException(404, "Código promocional inválido ou inexistente")


@router.post("/users/me/password", status_code=204, tags=["users"], dependencies=[Depends(limiter("change-password", auth=True))])
def change_password(data: ChangePasswordIn, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if get_settings().RATE_LIMIT_ENABLED and not hit(f"change-password-user:{user.id}", PASSWORD_CHANGE_PER_HOUR, 3600):
        raise HTTPException(429, "Muitas tentativas de troca de senha. Tente novamente em uma hora.")
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Senha atual incorreta")
    user.password_hash = hash_password(data.new_password)
    user.token_version += 1
    db.commit()
    _set_cookie(response, create_access_token(str(user.id), user.role, user.token_version))
    response.status_code = 204
    return response
