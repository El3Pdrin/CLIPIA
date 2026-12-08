"""Estúdio YouTube: conexão de canais via OAuth 2.0 do Google, tokens criptografados e sincronização.

- Nunca pede senha do Google: o usuário autoriza na página oficial do Google.
- Tokens ficam criptografados (Fernet) em youtube_channel_credentials e nunca são serializados.
- Escopo mínimo nesta fase: youtube.readonly (dados do canal). Envio de vídeos pedirá youtube.upload
  por autorização incremental, apenas quando o usuário for publicar.
- Sem credenciais do Google o recurso fica indisponível (503) — nunca simulado.
"""
import base64
import hashlib
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, NotFound, ProviderNotConfigured, UserInputError
from app.models import YoutubeChannel, YoutubeChannelCredential, utcnow
from app.services import notifications

log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
SCOPE_READONLY = "https://www.googleapis.com/auth/youtube.readonly"
SCOPE_UPLOAD = "https://www.googleapis.com/auth/youtube.upload"
SCOPE_ANALYTICS = "https://www.googleapis.com/auth/yt-analytics.readonly"
SCOPE_REVENUE = "https://www.googleapis.com/auth/yt-analytics-monetary.readonly"
SCOPES = [SCOPE_READONLY]
RETURN_PATHS = {"canais": "/app/youtube/canais", "publicacoes": "/app/youtube/publicacoes", "analytics": "/app/youtube/analytics"}
STATE_TTL = timedelta(minutes=10)
MAX_CHANNELS = 10
SYNC_INTERVAL = timedelta(hours=6)
VERIFIER_COOKIE = "yt_oauth_v"
HTTP_TIMEOUT = 15


class GoogleAuthError(Exception):
    """Autorização inválida/revogada (invalid_grant): o usuário precisa reconectar."""


class GoogleApiError(Exception):
    """Falha temporária ou de cota na API do Google."""


# ---------- disponibilidade e criptografia ----------
def _fernet():
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        return None
    s = get_settings()
    key = s.TOKEN_ENCRYPTION_KEY
    if not key:
        # Somente fora de produção: chave derivada da SECRET_KEY (produção exige TOKEN_ENCRYPTION_KEY).
        key = base64.urlsafe_b64encode(hashlib.sha256(f"yt-tokens:{s.SECRET_KEY}".encode()).digest()).decode()
    return Fernet(key.encode() if isinstance(key, str) else key)


def status() -> dict:
    s = get_settings()
    if not (s.GOOGLE_CLIENT_ID and s.GOOGLE_CLIENT_SECRET):
        return {"available": False, "reason": "not_configured",
                "message": "A conexão com o YouTube ainda não foi configurada pelo administrador."}
    if _fernet() is None:
        return {"available": False, "reason": "missing_dependency",
                "message": "A conexão com o YouTube está temporariamente indisponível."}
    return {"available": True, "reason": None, "message": None}


def ensure_available() -> None:
    st = status()
    if not st["available"]:
        raise ProviderNotConfigured(st["message"])


def encrypt(value: str | None) -> str | None:
    if value is None:
        return None
    f = _fernet()
    if f is None:
        raise ProviderNotConfigured("Criptografia indisponível")
    return f.encrypt(value.encode()).decode()


def decrypt(value: str | None) -> str | None:
    if value is None:
        return None
    f = _fernet()
    if f is None:
        raise ProviderNotConfigured("Criptografia indisponível")
    return f.decrypt(value.encode()).decode()


def redirect_uri() -> str:
    s = get_settings()
    return s.GOOGLE_OAUTH_REDIRECT_URI or f"{s.API_PUBLIC_URL.rstrip('/')}/api/v1/youtube/oauth/callback"


# ---------- HTTP (isolado para testes) ----------
def _post(url: str, data: dict) -> httpx.Response:
    with httpx.Client(timeout=HTTP_TIMEOUT) as c:
        return c.post(url, data=data)


def _get(url: str, params: dict, token: str) -> httpx.Response:
    with httpx.Client(timeout=HTTP_TIMEOUT) as c:
        return c.get(url, params=params, headers={"Authorization": f"Bearer {token}"})


def _token_request(data: dict) -> dict:
    s = get_settings()
    try:
        r = _post(TOKEN_URL, {**data, "client_id": s.GOOGLE_CLIENT_ID, "client_secret": s.GOOGLE_CLIENT_SECRET})
    except httpx.HTTPError as e:
        raise GoogleApiError("Não foi possível falar com o Google") from e
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code == 400 and body.get("error") in ("invalid_grant", "invalid_request"):
        raise GoogleAuthError(body.get("error"))
    if r.status_code != 200 or "access_token" not in body:
        raise GoogleApiError(f"Token endpoint HTTP {r.status_code}")
    return body


def _list_channels(access_token: str, **params) -> list[dict]:
    try:
        r = _get(CHANNELS_URL, {"part": "snippet,statistics", **params}, access_token)
    except httpx.HTTPError as e:
        raise GoogleApiError("Não foi possível falar com o YouTube") from e
    if r.status_code == 401:
        raise GoogleAuthError("unauthorized")
    if r.status_code != 200:
        raise GoogleApiError(f"YouTube API HTTP {r.status_code}")
    return r.json().get("items", [])


# ---------- fluxo OAuth ----------
def start_connect(user_id, *, upload: bool = False, analytics: bool = False, revenue: bool = False,
                  ret: str = "canais") -> tuple[str, str]:
    """Retorna (url de autorização do Google, code_verifier para o cookie httpOnly).

    upload=True pede também youtube.upload (autorização incremental, só quando o usuário vai publicar)."""
    ensure_available()
    s = get_settings()
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    now = datetime.now(UTC)
    state = jwt.encode({"sub": str(user_id), "purpose": "yt_oauth", "vh": hashlib.sha256(verifier.encode()).hexdigest()[:32],
                        "ret": ret if ret in RETURN_PATHS else "canais", "iat": now, "exp": now + STATE_TTL},
                       s.SECRET_KEY, algorithm="HS256")
    params = {
        "client_id": s.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": " ".join(SCOPES + ([SCOPE_UPLOAD] if upload else []) + ([SCOPE_ANALYTICS] if analytics or revenue else [])
                          + ([SCOPE_REVENUE] if revenue else [])),
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent select_account",
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{AUTH_URL}?{urlencode(params)}", verifier


def verify_state(state: str, verifier: str | None, user_id) -> dict:
    try:
        data = jwt.decode(state, get_settings().SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise UserInputError("Autorização expirada. Tente conectar novamente.", code="estado") from None
    if (data.get("purpose") != "yt_oauth" or data.get("sub") != str(user_id) or not verifier
            or hashlib.sha256(verifier.encode()).hexdigest()[:32] != data.get("vh")):
        raise UserInputError("Autorização inválida. Tente conectar novamente.", code="estado")
    return data


def state_return(state: str | None) -> str:
    """Destino de retorno gravado no state (sem validar assinatura de tempo: usado apenas para redirecionar)."""
    try:
        data = jwt.decode(state or "", get_settings().SECRET_KEY, algorithms=["HS256"], options={"verify_exp": False})
    except jwt.PyJWTError:
        return RETURN_PATHS["canais"]
    return RETURN_PATHS.get(data.get("ret"), RETURN_PATHS["canais"])


def complete_connect(db: Session, user_id, code: str, verifier: str) -> list[YoutubeChannel]:
    ensure_available()
    try:
        tok = _token_request({"code": code, "grant_type": "authorization_code", "redirect_uri": redirect_uri(),
                              "code_verifier": verifier})
    except GoogleAuthError:
        raise UserInputError("O Google recusou a autorização. Tente conectar novamente.", code="negado") from None
    except GoogleApiError:
        raise UserInputError("O Google não respondeu. Tente novamente em instantes.", code="google") from None
    granted = set((tok.get("scope") or "").split())
    if SCOPE_READONLY not in granted:
        raise UserInputError("É preciso permitir o acesso aos dados do canal para conectar.", code="escopo")
    if not tok.get("refresh_token"):
        raise UserInputError("O Google não liberou acesso contínuo. Tente conectar novamente.", code="google")
    try:
        items = _list_channels(tok["access_token"], mine="true")
    except (GoogleAuthError, GoogleApiError):
        raise UserInputError("Não foi possível ler os dados do canal. Tente novamente.", code="google") from None
    if not items:
        raise UserInputError("Esta conta Google não possui um canal no YouTube.", code="sem_canal")

    existing = {c.youtube_channel_id: c for c in db.scalars(select(YoutubeChannel).where(YoutubeChannel.user_id == user_id))}
    active = sum(1 for c in existing.values() if c.status != "disconnected")
    new_ids = [i["id"] for i in items if i["id"] not in existing or existing[i["id"]].status == "disconnected"]
    if active + len(new_ids) > MAX_CHANNELS:
        raise UserInputError(f"Limite de {MAX_CHANNELS} canais conectados atingido.", code="limite")

    expires = utcnow() + timedelta(seconds=int(tok.get("expires_in", 3600)) - 60)
    out = []
    for item in items:
        ch = existing.get(item["id"])
        if ch is None:
            ch = YoutubeChannel(user_id=user_id, youtube_channel_id=item["id"], title=item["snippet"]["title"])
            db.add(ch)
        _apply_metadata(ch, item)
        ch.status, ch.last_error, ch.disconnected_at = "active", None, None
        db.flush()
        cred = db.scalar(select(YoutubeChannelCredential).where(YoutubeChannelCredential.channel_id == ch.id))
        if cred is None:
            cred = YoutubeChannelCredential(channel_id=ch.id)
            db.add(cred)
        cred.refresh_token_enc = encrypt(tok["refresh_token"])
        cred.access_token_enc = encrypt(tok["access_token"])
        cred.access_token_expires_at = expires
        cred.scopes = sorted(granted)
        cred.revoked_at = None
        out.append(ch)
    db.flush()
    _ensure_default(db, user_id)
    return out


def _apply_metadata(ch: YoutubeChannel, item: dict) -> None:
    sn, st = item.get("snippet", {}), item.get("statistics", {})
    thumbs = sn.get("thumbnails", {})
    ch.title = (sn.get("title") or ch.title)[:200]
    ch.description = (sn.get("description") or "")[:5000]
    ch.custom_url = (sn.get("customUrl") or None) and sn["customUrl"][:200]
    ch.thumbnail_url = next((thumbs[k]["url"] for k in ("medium", "high", "default") if k in thumbs), None)
    ch.hidden_subscriber_count = bool(st.get("hiddenSubscriberCount"))
    ch.subscriber_count = None if ch.hidden_subscriber_count else _int(st.get("subscriberCount"))
    ch.view_count = _int(st.get("viewCount"))
    ch.video_count = _int(st.get("videoCount"))
    ch.last_synced_at = utcnow()


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _ensure_default(db: Session, user_id) -> None:
    chans = list(db.scalars(select(YoutubeChannel).where(YoutubeChannel.user_id == user_id, YoutubeChannel.status != "disconnected")
                            .order_by(YoutubeChannel.created_at)))
    if chans and not any(c.is_default for c in chans):
        chans[0].is_default = True


# ---------- operações sobre canais ----------
def get_owned(db: Session, user_id, channel_id: uuid.UUID) -> YoutubeChannel:
    ch = db.get(YoutubeChannel, channel_id)
    if ch is None or ch.user_id != user_id or ch.status == "disconnected":
        raise NotFound("Canal não encontrado")
    return ch


def has_scope(db: Session, ch: YoutubeChannel, scope: str) -> bool:
    cred = db.scalar(select(YoutubeChannelCredential).where(YoutubeChannelCredential.channel_id == ch.id))
    return bool(cred and cred.revoked_at is None and scope in (cred.scopes or []))


def _access_token(db: Session, ch: YoutubeChannel) -> str:
    cred = db.scalar(select(YoutubeChannelCredential).where(YoutubeChannelCredential.channel_id == ch.id))
    if cred is None or cred.revoked_at is not None or not cred.refresh_token_enc:
        raise GoogleAuthError("no_credentials")
    exp = cred.access_token_expires_at
    if cred.access_token_enc and exp and (exp if exp.tzinfo else exp.replace(tzinfo=UTC)) > utcnow():
        return decrypt(cred.access_token_enc)
    tok = _token_request({"grant_type": "refresh_token", "refresh_token": decrypt(cred.refresh_token_enc)})
    cred.access_token_enc = encrypt(tok["access_token"])
    cred.access_token_expires_at = utcnow() + timedelta(seconds=int(tok.get("expires_in", 3600)) - 60)
    if tok.get("refresh_token"):
        cred.refresh_token_enc = encrypt(tok["refresh_token"])
    return tok["access_token"]


def sync_channel(db: Session, ch: YoutubeChannel) -> YoutubeChannel:
    """Atualiza dados públicos do canal pela API oficial. Autorização inválida → token_expired + notificação."""
    ensure_available()
    try:
        items = _list_channels(_access_token(db, ch), id=ch.youtube_channel_id)
    except GoogleAuthError:
        if ch.status != "token_expired":
            ch.status = "token_expired"
            ch.last_error = "A autorização expirou ou foi revogada. Reconecte o canal."
            notifications.notify(db, ch.user_id, "youtube_channel", f"Reconecte o canal {ch.title}",
                                 "A autorização do YouTube expirou ou foi revogada.", link="/app/youtube/canais",
                                 dedupe_key=f"yt_reauth:{ch.id}:{utcnow().date()}")
        return ch
    except GoogleApiError as e:
        log.warning("Falha ao sincronizar canal %s: %s", ch.id, e)
        ch.status, ch.last_error = "error", "Não foi possível sincronizar agora. Tente novamente mais tarde."
        return ch
    if not items:
        ch.status, ch.last_error = "error", "O canal não foi encontrado no YouTube."
        return ch
    _apply_metadata(ch, items[0])
    ch.status, ch.last_error = "active", None
    return ch


def set_default(db: Session, user_id, channel_id: uuid.UUID) -> YoutubeChannel:
    ch = get_owned(db, user_id, channel_id)
    if ch.status != "active":
        raise Conflict("Reconecte o canal antes de defini-lo como padrão.")
    db.execute(update(YoutubeChannel).where(YoutubeChannel.user_id == user_id).values(is_default=False))
    ch.is_default = True
    return ch


def disconnect(db: Session, user_id, channel_id: uuid.UUID) -> None:
    ch = get_owned(db, user_id, channel_id)
    cred = db.scalar(select(YoutubeChannelCredential).where(YoutubeChannelCredential.channel_id == ch.id))
    if cred is not None:
        # Revoga só se nenhum outro canal ativo do usuário usa o mesmo token (mesma conta Google).
        token = None
        try:
            token = decrypt(cred.refresh_token_enc)
        except Exception:  # noqa: BLE001 - token ilegível: apenas remove
            pass
        db.delete(cred)
        db.flush()
        if token and not _token_shared(db, user_id, ch.id, token):
            try:
                _post(REVOKE_URL, {"token": token})
            except httpx.HTTPError:
                log.warning("Revogação do token no Google falhou para o canal %s", ch.id)
    ch.status, ch.is_default, ch.disconnected_at, ch.last_error = "disconnected", False, utcnow(), None
    db.flush()
    _ensure_default(db, user_id)


def _token_shared(db: Session, user_id, channel_id, token: str) -> bool:
    rows = db.scalars(select(YoutubeChannelCredential).join(YoutubeChannel, YoutubeChannel.id == YoutubeChannelCredential.channel_id)
                      .where(YoutubeChannel.user_id == user_id, YoutubeChannel.id != channel_id))
    for c in rows:
        try:
            if decrypt(c.refresh_token_enc) == token:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def sync_due_channels() -> int:
    """Tarefa periódica: sincroniza canais ativos não atualizados há SYNC_INTERVAL."""
    from app.core.db import SessionLocal

    if not status()["available"]:
        return 0
    n = 0
    with SessionLocal() as db:
        ids = list(db.scalars(select(YoutubeChannel.id).where(
            YoutubeChannel.status == "active",
            (YoutubeChannel.last_synced_at.is_(None)) | (YoutubeChannel.last_synced_at < utcnow() - SYNC_INTERVAL)).limit(200)))
    for cid in ids:
        with SessionLocal() as db:
            ch = db.get(YoutubeChannel, cid)
            if ch is not None:
                sync_channel(db, ch)
                db.commit()
                n += 1
    return n


def serialize(ch: YoutubeChannel) -> dict:
    return {
        "id": str(ch.id),
        "youtube_channel_id": ch.youtube_channel_id,
        "title": ch.title,
        "description": ch.description[:300],
        "custom_url": ch.custom_url,
        "thumbnail_url": ch.thumbnail_url,
        "subscriber_count": None if ch.hidden_subscriber_count else ch.subscriber_count,
        "hidden_subscriber_count": ch.hidden_subscriber_count,
        "view_count": ch.view_count,
        "video_count": ch.video_count,
        "status": ch.status,
        "is_default": ch.is_default,
        "last_synced_at": ch.last_synced_at.isoformat() if ch.last_synced_at else None,
        "last_error": ch.last_error,
        "connected_at": ch.created_at.isoformat() if ch.created_at else None,
    }
