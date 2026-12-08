"""Estúdio YouTube — Fila de Publicação.

Regras:
- Nada é enviado ao YouTube sem confirmação explícita: o usuário revisa canal, título, descrição, thumbnail,
  visibilidade e data, e confirma com a "impressão digital" (fingerprint) exata desses dados. Qualquer edição
  posterior invalida a confirmação.
- Upload pela API oficial (videos.insert, protocolo resumable) em partes, com retomada da sessão interrompida.
- Escopo youtube.upload pedido por autorização incremental apenas quando o usuário for publicar.
- Cota diária da API respeitada (orçamento configurável); publicar não consome créditos da carteira.
"""
import hashlib
import json
import logging
import os
import tempfile
import time
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, DomainError, NotFound, UserInputError
from app.models import (
    VideoAsset,
    VideoProject,
    YoutubeChannel,
    YoutubePublication,
    YoutubeUploadAttempt,
    utcnow,
)
from app.providers.registry import get_storage
from app.services import notifications
from app.services import youtube as yt
from app.services import youtube_production as prod

log = logging.getLogger(__name__)

UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
THUMB_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
CHUNK = 8 * 1024 * 1024  # múltiplo de 256 KiB, exigido pelo protocolo resumable
HTTP_TIMEOUT = 120
STALE_UPLOAD = timedelta(minutes=30)
QUOTA_TZ = "America/Los_Angeles"  # a cota do Google reinicia à meia-noite do horário do Pacífico

EDITABLE = ("draft", "in_review", "awaiting_approval", "scheduled", "failed", "cancelled")
ACTIVE = ("approved", "preparing", "uploading")
CANCELLABLE = ("draft", "in_review", "awaiting_approval", "approved", "scheduled", "preparing", "uploading", "failed")
DELETABLE = ("draft", "in_review", "awaiting_approval", "failed", "cancelled")
VISIBILITIES = ("private", "unlisted", "public")
CATEGORIES = {
    "1": "Filmes e animação", "2": "Automóveis", "10": "Música", "15": "Animais", "17": "Esportes", "19": "Viagens e eventos",
    "20": "Jogos", "22": "Pessoas e blogs", "23": "Comédia", "24": "Entretenimento", "25": "Notícias e política",
    "26": "Guias e estilo", "27": "Educação", "28": "Ciência e tecnologia", "29": "ONGs e ativismo",
}
DEFAULT_OPTIONS = {"category_id": "27", "default_language": "pt-BR", "made_for_kids": None,
                   "contains_synthetic_media": True, "notify_subscribers": True}
HISTORY = ("published", "cancelled")


class UploadError(Exception):
    def __init__(self, message: str, *, http_status: int | None = None, retry: bool = False, reset_session: bool = False):
        super().__init__(message)
        self.message, self.http_status, self.retry, self.reset_session = message, http_status, retry, reset_session


# ---------- validação ----------
class OptionsIn(BaseModel):
    category_id: str | None = None
    default_language: str | None = Field(None, max_length=16)
    made_for_kids: bool | None = None
    contains_synthetic_media: bool | None = None
    notify_subscribers: bool | None = None

    @field_validator("category_id")
    @classmethod
    def _cat(cls, v):
        if v is not None and v not in CATEGORIES:
            raise ValueError("Categoria inválida")
        return v


class PublicationPatch(BaseModel):
    title: str | None = Field(None, max_length=100)
    description: str | None = Field(None, max_length=5000)
    tags: list[str] | None = Field(None, max_length=60)
    channel_id: uuid.UUID | None = None
    visibility: str | None = None
    scheduled_at: datetime | None = None
    clear_schedule: bool = False
    thumbnail_asset_id: uuid.UUID | None = None
    options: OptionsIn | None = None

    @field_validator("visibility")
    @classmethod
    def _vis(cls, v):
        if v is not None and v not in VISIBILITIES:
            raise ValueError("Visibilidade inválida")
        return v


def _clean_tags(tags: list[str]) -> list[str]:
    out, total = [], 0
    for t in tags:
        t = " ".join(str(t).replace("<", "").replace(">", "").replace(",", " ").split())[:100]
        if not t or t.lower() in (x.lower() for x in out):
            continue
        cost = len(t) + (2 if " " in t else 0) + (1 if out else 0)
        if total + cost > 500:
            break
        out.append(t)
        total += cost
    return out


def _aware(d: datetime | None) -> datetime | None:
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=utcnow().tzinfo)


# ---------- acesso ----------
def get_owned(db: Session, user_id, pub_id: uuid.UUID) -> YoutubePublication:
    pub = db.get(YoutubePublication, pub_id)
    if pub is None or pub.user_id != user_id:
        raise NotFound("Publicação não encontrada")
    return pub


def _log(db: Session, pub: YoutubePublication, action: str, message: str = "", *, outcome: str = "ok",
         http_status: int | None = None, quota: int = 0) -> None:
    db.add(YoutubeUploadAttempt(publication_id=pub.id, user_id=pub.user_id, action=action, outcome=outcome,
                                http_status=http_status, quota_units=quota, message=message[:2000]))


def _latest_render(db: Session, project_id) -> VideoAsset | None:
    return db.scalar(select(VideoAsset).where(VideoAsset.project_id == project_id, VideoAsset.kind.in_(("render", "manifest")))
                     .order_by(VideoAsset.created_at.desc()).limit(1))


def _project_thumbs(db: Session, project_id) -> list[VideoAsset]:
    rows = db.scalars(select(VideoAsset).where(VideoAsset.project_id == project_id, VideoAsset.kind == "thumbnail")
                      .order_by(VideoAsset.created_at.desc()))
    return [t for t in rows if not (t.meta or {}).get("replaced_by")]


def create_from_production(db: Session, user, project_id: uuid.UUID) -> YoutubePublication:
    p = prod.get_owned(db, user.id, project_id)
    render = _latest_render(db, p.id)
    if render is None:
        raise UserInputError("Produza o vídeo antes de enviá-lo para a fila.", code="sem_video")
    open_pub = db.scalar(select(YoutubePublication).where(
        YoutubePublication.user_id == user.id, YoutubePublication.project_id == p.id,
        YoutubePublication.status.notin_(("published", "cancelled", "failed"))).limit(1))
    if open_pub is not None:
        raise Conflict("Este vídeo já está na fila de publicação.")
    s = p.settings or {}
    meta = s.get("metadata") or {}
    channel = None
    if s.get("channel_id"):
        channel = db.get(YoutubeChannel, uuid.UUID(s["channel_id"]))
    if channel is None or channel.user_id != user.id or channel.status == "disconnected":
        channel = db.scalar(select(YoutubeChannel).where(YoutubeChannel.user_id == user.id, YoutubeChannel.status != "disconnected")
                            .order_by(YoutubeChannel.is_default.desc(), YoutubeChannel.created_at).limit(1))
    title = (meta.get("selected_title") or (p.script or {}).get("title") or p.title or "").replace("<", "").replace(">", "")[:100]
    thumb = s.get("thumbnail_asset_id")
    lang = s.get("language") or (s.get("brief") or {}).get("language") or "pt-BR"
    pub = YoutubePublication(
        user_id=user.id, project_id=p.id, channel_id=channel.id if channel else None, video_asset_id=render.id,
        thumbnail_asset_id=uuid.UUID(thumb) if thumb else None, title=title or "Sem título",
        description=(meta.get("description") or "").replace("<", "").replace(">", "")[:5000],
        tags=_clean_tags(meta.get("tags") or []), visibility="private", status="draft",
        options={**DEFAULT_OPTIONS, "default_language": lang[:16]},
    )
    db.add(pub)
    db.flush()
    _log(db, pub, "created", "Adicionado à fila como rascunho.")
    return pub


def _invalidate(pub: YoutubePublication) -> None:
    """Qualquer edição volta a publicação para rascunho e exige nova revisão e confirmação."""
    pub.status = "draft"
    pub.confirmed_at = None
    pub.confirmed_fingerprint = None
    pub.review = {}
    pub.error_message = None


def update(db: Session, user, pub: YoutubePublication, data: PublicationPatch) -> YoutubePublication:
    if pub.status not in EDITABLE:
        raise Conflict("Esta publicação não pode ser alterada agora.")
    fields = data.model_fields_set
    if "title" in fields and data.title is not None:
        pub.title = data.title.strip()
    if "description" in fields and data.description is not None:
        pub.description = data.description
    if "tags" in fields and data.tags is not None:
        pub.tags = _clean_tags(data.tags)
    if "channel_id" in fields and data.channel_id is not None:
        ch = yt.get_owned(db, user.id, data.channel_id)
        if pub.channel_id != ch.id:
            pub.channel_id = ch.id
            pub.upload_session_url, pub.bytes_uploaded = None, 0
    if "visibility" in fields and data.visibility is not None:
        pub.visibility = data.visibility
    if data.clear_schedule:
        pub.scheduled_at = None
    elif "scheduled_at" in fields and data.scheduled_at is not None:
        when = _aware(data.scheduled_at)
        if when < utcnow() + timedelta(minutes=5):
            raise UserInputError("Escolha uma data e horário pelo menos 5 minutos à frente.", code="agenda")
        if when > utcnow() + timedelta(days=180):
            raise UserInputError("O agendamento pode ser feito para até 6 meses.", code="agenda")
        pub.scheduled_at = when
    if "thumbnail_asset_id" in fields:
        if data.thumbnail_asset_id is None:
            pub.thumbnail_asset_id = None
        else:
            ids = {t.id for t in _project_thumbs(db, pub.project_id)} if pub.project_id else set()
            if data.thumbnail_asset_id not in ids:
                raise NotFound("Thumbnail não encontrada nesta produção")
            pub.thumbnail_asset_id = data.thumbnail_asset_id
    if data.options is not None:
        opts = dict(pub.options or DEFAULT_OPTIONS)
        opts.update({k: v for k, v in data.options.model_dump().items() if k in data.options.model_fields_set})
        pub.options = opts
    if pub.project_id and pub.status in ("draft", "failed", "cancelled", "in_review", "awaiting_approval", "scheduled"):
        render = _latest_render(db, pub.project_id)  # usa sempre o vídeo mais recente da produção
        if render and render.id != pub.video_asset_id:
            pub.video_asset_id, pub.upload_session_url, pub.bytes_uploaded = render.id, None, 0
    if pub.status == "scheduled" or pub.confirmed_at:
        _log(db, pub, "edited", "Dados alterados: a confirmação anterior foi descartada.")
    _invalidate(pub)
    return pub


# ---------- revisão e confirmação ----------
def fingerprint(pub: YoutubePublication) -> str:
    payload = {
        "channel": str(pub.channel_id), "video": str(pub.video_asset_id), "title": pub.title, "description": pub.description,
        "tags": pub.tags or [], "thumbnail": str(pub.thumbnail_asset_id), "visibility": pub.visibility,
        "scheduled_at": _aware(pub.scheduled_at).isoformat() if pub.scheduled_at else None, "options": pub.options or {},
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def issues(db: Session, pub: YoutubePublication) -> list[dict]:
    out = []

    def add(code, message, field=None):
        out.append({"code": code, "message": message, "field": field})

    ch = db.get(YoutubeChannel, pub.channel_id) if pub.channel_id else None
    if ch is None or ch.user_id != pub.user_id or ch.status == "disconnected":
        add("canal", "Selecione um canal conectado.", "channel_id")
    elif ch.status != "active":
        add("canal_reconectar", "Reconecte o canal: a autorização do YouTube expirou ou foi revogada.", "channel_id")
    elif not yt.has_scope(db, ch, yt.SCOPE_UPLOAD):
        add("escopo_upload", "Autorize o envio de vídeos para este canal (permissão youtube.upload).", "channel_id")
    video = db.get(VideoAsset, pub.video_asset_id) if pub.video_asset_id else None
    if video is None or video.user_id != pub.user_id:
        add("video", "O vídeo desta publicação não foi encontrado. Produza o vídeo novamente.")
    elif video.kind != "render" or video.is_mock:
        add("video_demo", "Esta produção só tem uma prévia de demonstração. Monte o vídeo real (FFmpeg) antes de publicar.")
    title = (pub.title or "").strip()
    if not title:
        add("titulo", "Informe um título.", "title")
    elif len(title) > 100 or "<" in title or ">" in title:
        add("titulo", "O título deve ter até 100 caracteres, sem os sinais < e >.", "title")
    if len((pub.description or "").encode()) > 5000 or "<" in (pub.description or "") or ">" in (pub.description or ""):
        add("descricao", "A descrição deve ter até 5.000 bytes, sem os sinais < e >.", "description")
    if (pub.options or {}).get("made_for_kids") is None:
        add("criancas", "Declare se o vídeo é ou não conteúdo feito para crianças (exigência do YouTube).", "made_for_kids")
    if pub.scheduled_at and _aware(pub.scheduled_at) < utcnow():
        add("agenda", "A data de agendamento já passou. Escolha outra ou publique agora.", "scheduled_at")
    return out


def review(db: Session, pub: YoutubePublication) -> YoutubePublication:
    if pub.status not in ("draft", "in_review", "awaiting_approval", "failed", "cancelled"):
        raise Conflict("Esta publicação não está em edição.")
    found = issues(db, pub)
    pub.confirmed_at, pub.confirmed_fingerprint = None, None
    pub.review = {"issues": found, "checked_at": utcnow().isoformat()}
    pub.status = "in_review" if found else "awaiting_approval"
    pub.error_message = None
    return pub


def confirm(db: Session, user, pub: YoutubePublication, fp: str, when: str) -> YoutubePublication:
    """Confirmação explícita do usuário. Só ela libera o envio ao YouTube."""
    if pub.status != "awaiting_approval":
        raise Conflict("Revise a publicação antes de confirmar.")
    if when not in ("now", "schedule"):
        raise UserInputError("Escolha publicar agora ou agendar.")
    if when == "now" and pub.scheduled_at is not None:
        raise UserInputError("Esta publicação tem data agendada. Remova o agendamento para publicar agora.", code="agenda")
    if when == "schedule" and pub.scheduled_at is None:
        raise UserInputError("Defina a data e o horário do agendamento.", code="agenda")
    found = issues(db, pub)
    if found:
        pub.status, pub.review = "in_review", {"issues": found, "checked_at": utcnow().isoformat()}
        raise UserInputError(found[0]["message"], code="revisao")
    if not fp or fp != fingerprint(pub):
        raise Conflict("Os dados mudaram desde a revisão. Revise e confirme novamente.")
    pub.confirmed_at, pub.confirmed_fingerprint = utcnow(), fp
    pub.error_message, pub.progress, pub.youtube_video_id = None, 0, None
    if when == "schedule":
        pub.status = "scheduled"
        _log(db, pub, "confirmed", f"Agendamento confirmado para {_aware(pub.scheduled_at).isoformat()}.")
    else:
        pub.status = "preparing"
        _log(db, pub, "confirmed", "Publicação confirmada pelo usuário para envio imediato.")
    return pub


def cancel(db: Session, pub: YoutubePublication) -> YoutubePublication:
    if pub.status not in CANCELLABLE:
        raise Conflict("Esta publicação não pode ser cancelada.")
    was = pub.status
    pub.status, pub.confirmed_at, pub.confirmed_fingerprint = "cancelled", None, None
    pub.upload_session_url, pub.bytes_uploaded, pub.progress = None, 0, 0
    _log(db, pub, "cancelled", "Envio interrompido pelo usuário." if was == "uploading" else "Cancelado pelo usuário.")
    return pub


def retry(db: Session, pub: YoutubePublication) -> YoutubePublication:
    """Reprocessa uma falha. Vale a confirmação anterior somente se nada mudou desde então."""
    if pub.status != "failed":
        raise Conflict("Somente publicações com falha podem ser reprocessadas.")
    if not pub.confirmed_at or pub.confirmed_fingerprint != fingerprint(pub):
        raise DomainError("Revise e confirme a publicação novamente antes de reenviar.")
    found = issues(db, pub)
    found = [i for i in found if i["code"] != "agenda"]
    if found:
        raise UserInputError(found[0]["message"], code="revisao")
    pub.error_message = None
    if pub.scheduled_at and _aware(pub.scheduled_at) > utcnow():
        pub.status = "scheduled"
    else:
        pub.status = "preparing"
    _log(db, pub, "retry", "Reprocessamento solicitado pelo usuário.")
    return pub


def delete(db: Session, pub: YoutubePublication) -> None:
    if pub.status not in DELETABLE:
        raise Conflict("Cancele a publicação antes de removê-la da fila.")
    db.delete(pub)


# ---------- cota ----------
def _quota_day_start() -> datetime:
    tz = ZoneInfo(QUOTA_TZ)
    now = utcnow().astimezone(tz)
    return now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(utcnow().tzinfo)


def quota_used(db: Session) -> int:
    """A cota é do projeto no Google (compartilhada por todos os usuários da CLIPIA)."""
    return int(db.scalar(select(func.coalesce(func.sum(YoutubeUploadAttempt.quota_units), 0))
                         .where(YoutubeUploadAttempt.created_at >= _quota_day_start())) or 0)


def quota_status(db: Session) -> dict:
    s = get_settings()
    used = quota_used(db)
    return {"used": used, "limit": s.YOUTUBE_UPLOAD_DAILY_QUOTA, "upload_cost": s.YOUTUBE_UPLOAD_QUOTA_COST,
            "uploads_left": max(0, (s.YOUTUBE_UPLOAD_DAILY_QUOTA - used) // max(1, s.YOUTUBE_UPLOAD_QUOTA_COST)),
            "resets_at": (_quota_day_start() + timedelta(days=1)).isoformat()}


# ---------- HTTP da API do YouTube (isolado para testes) ----------
def _http_init(token: str, metadata: dict, size: int, content_type: str, notify: bool) -> httpx.Response:
    with httpx.Client(timeout=HTTP_TIMEOUT) as c:
        return c.post(UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status",
                                          "notifySubscribers": "true" if notify else "false"},
                      json=metadata, headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Length": str(size),
                                              "X-Upload-Content-Type": content_type})


def _http_put(session_url: str, token: str, data: bytes, start: int, total: int) -> httpx.Response:
    end = start + len(data) - 1
    with httpx.Client(timeout=HTTP_TIMEOUT) as c:
        return c.put(session_url, content=data, headers={"Authorization": f"Bearer {token}",
                                                          "Content-Range": f"bytes {start}-{end}/{total}"})


def _http_status(session_url: str, token: str, total: int) -> httpx.Response:
    with httpx.Client(timeout=HTTP_TIMEOUT) as c:
        return c.put(session_url, headers={"Authorization": f"Bearer {token}", "Content-Range": f"bytes */{total}",
                                           "Content-Length": "0"})


def _http_thumbnail(token: str, video_id: str, data: bytes, content_type: str) -> httpx.Response:
    with httpx.Client(timeout=HTTP_TIMEOUT) as c:
        return c.post(THUMB_URL, params={"videoId": video_id}, content=data,
                      headers={"Authorization": f"Bearer {token}", "Content-Type": content_type})


def _api_reason(r: httpx.Response) -> str:
    try:
        errs = r.json().get("error", {}).get("errors", [])
        return errs[0].get("reason", "") if errs else ""
    except Exception:  # noqa: BLE001
        return ""


def _raise_for(r: httpx.Response) -> None:
    reason = _api_reason(r)
    code = r.status_code
    if code == 401:
        raise UploadError("A autorização do YouTube expirou. Reconecte o canal.", http_status=code)
    if code == 403 and reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"):
        raise UploadError("A cota diária da API do YouTube foi atingida. Tente novamente após o reinício da cota.", http_status=code)
    if code == 403 and reason == "forbidden":
        raise UploadError("O YouTube recusou o envio para este canal. Verifique as permissões da conta.", http_status=code)
    if code == 400 and reason == "uploadLimitExceeded":
        raise UploadError("O canal atingiu o limite de envios do YouTube por enquanto.", http_status=code)
    if code in (404, 410):
        raise UploadError("A sessão de envio expirou. Reprocesse para reiniciar o envio.", http_status=code, reset_session=True)
    if code >= 500 or code == 429:
        raise UploadError("O YouTube está instável no momento.", http_status=code, retry=True)
    raise UploadError(f"O YouTube recusou os dados da publicação ({reason or code}). Revise e tente novamente.", http_status=code)


def _metadata(pub: YoutubePublication) -> dict:
    o = {**DEFAULT_OPTIONS, **(pub.options or {})}
    snippet = {"title": pub.title, "description": pub.description, "tags": pub.tags or [], "categoryId": o["category_id"]}
    if o.get("default_language"):
        snippet["defaultLanguage"] = o["default_language"]
        snippet["defaultAudioLanguage"] = o["default_language"]
    return {"snippet": snippet,
            "status": {"privacyStatus": pub.visibility, "selfDeclaredMadeForKids": bool(o.get("made_for_kids")),
                       "containsSyntheticMedia": bool(o.get("contains_synthetic_media")), "embeddable": True}}


# ---------- execução (worker) ----------
def _fail(db: Session, pub: YoutubePublication, message: str, http_status: int | None = None) -> None:
    pub.status, pub.error_message = "failed", message
    _log(db, pub, "failed", message, outcome="error", http_status=http_status)
    notifications.notify(db, pub.user_id, "youtube_publication", "Falha ao publicar no YouTube", f"{pub.title}: {message}",
                         link="/app/youtube/publicacoes", dedupe_key=f"yt_pub_fail:{pub.id}:{pub.attempts}")


def _still_running(db: Session, pub: YoutubePublication) -> bool:
    db.refresh(pub, ["status"])
    return pub.status == "uploading"


def run_upload(pub_id: str) -> None:
    from app.core.db import SessionLocal

    with SessionLocal() as db:
        pub = db.get(YoutubePublication, uuid.UUID(pub_id))
        if pub is None or pub.status not in ("preparing", "uploading"):
            return
        try:
            _upload(db, pub)
        except Exception:  # noqa: BLE001 - falha inesperada: registra e libera para reprocessamento
            log.exception("Falha inesperada no envio da publicação %s", pub_id)
            db.rollback()
            pub = db.get(YoutubePublication, uuid.UUID(pub_id))
            if pub is not None and pub.status in ("preparing", "uploading"):
                _fail(db, pub, "Erro interno durante o envio. Reprocesse para tentar novamente.")
        db.commit()


def _upload(db: Session, pub: YoutubePublication) -> None:
    s = get_settings()
    if not pub.confirmed_at or pub.confirmed_fingerprint != fingerprint(pub):
        _fail(db, pub, "Os dados mudaram após a confirmação. Revise e confirme novamente.")
        return
    blocking = [i for i in issues(db, pub) if i["code"] != "agenda"]
    if blocking:
        _fail(db, pub, blocking[0]["message"])
        return
    yt.ensure_available()
    ch = db.get(YoutubeChannel, pub.channel_id)
    video = db.get(VideoAsset, pub.video_asset_id)
    total = int(video.size_bytes or 0)

    resuming = bool(pub.upload_session_url)
    if not resuming and quota_used(db) + s.YOUTUBE_UPLOAD_QUOTA_COST > s.YOUTUBE_UPLOAD_DAILY_QUOTA:
        _fail(db, pub, "A cota diária de envios da CLIPIA para o YouTube foi atingida. Tente novamente após o reinício da cota.")
        return
    try:
        token = yt._access_token(db, ch)
    except yt.GoogleAuthError:
        ch.status, ch.last_error = "token_expired", "A autorização expirou ou foi revogada. Reconecte o canal."
        _fail(db, pub, "A autorização do YouTube expirou. Reconecte o canal e reprocesse.")
        return
    except yt.GoogleApiError:
        _fail(db, pub, "Não foi possível falar com o Google agora. Reprocesse em instantes.")
        return

    work = tempfile.mkdtemp(prefix="ytpub_")
    path = os.path.join(work, "video.mp4")
    try:
        get_storage().get_file(video.storage_key, path)
        total = os.path.getsize(path)
        pub.status, pub.attempts = "uploading", pub.attempts + 1
        db.commit()

        offset = 0
        if resuming:
            r = _http_status(yt.decrypt(pub.upload_session_url), token, total)
            if r.status_code in (200, 201):
                return _finish(db, pub, ch, token, r.json())
            if r.status_code == 308:
                rng = r.headers.get("Range")
                offset = int(rng.split("-")[1]) + 1 if rng else 0
                _log(db, pub, "resumed", f"Envio retomado a partir de {offset} de {total} bytes.", http_status=308)
            else:
                pub.upload_session_url, pub.bytes_uploaded = None, 0
                resuming = False
        if not resuming:
            r = _http_init(token, _metadata(pub), total, video.content_type or "video/mp4",
                           bool((pub.options or {}).get("notify_subscribers", True)))
            _log(db, pub, "upload_started", "Sessão de envio criada no YouTube.", http_status=r.status_code,
                 quota=s.YOUTUBE_UPLOAD_QUOTA_COST if r.status_code == 200 else 0, outcome="ok" if r.status_code == 200 else "error")
            if r.status_code != 200 or not r.headers.get("Location"):
                _raise_for(r)
            pub.upload_session_url = yt.encrypt(r.headers["Location"])
            db.commit()
        session_url = yt.decrypt(pub.upload_session_url)

        with open(path, "rb") as fh:
            while True:
                if not _still_running(db, pub):
                    return  # cancelado pelo usuário entre as partes
                fh.seek(offset)
                data = fh.read(CHUNK)
                r = None
                for attempt in range(4):
                    try:
                        r = _http_put(session_url, token, data, offset, total)
                    except httpx.HTTPError:
                        r = None
                    if r is not None and r.status_code not in (500, 502, 503, 504, 429):
                        break
                    time.sleep(min(2 ** attempt, 8))
                if r is None:
                    raise UploadError("Conexão com o YouTube interrompida.", retry=True)
                if r.status_code in (200, 201):
                    return _finish(db, pub, ch, token, r.json())
                if r.status_code != 308:
                    _raise_for(r)
                rng = r.headers.get("Range")
                offset = int(rng.split("-")[1]) + 1 if rng else offset + len(data)
                pub.bytes_uploaded = offset
                pub.progress = min(90, 5 + int(85 * offset / max(1, total)))
                db.commit()
    except UploadError as e:
        if e.reset_session:
            pub.upload_session_url, pub.bytes_uploaded = None, 0
        msg = e.message + (" O envio pode ser retomado em Reprocessar." if e.retry and pub.upload_session_url else "")
        _fail(db, pub, msg, e.http_status)
    finally:
        try:
            if os.path.exists(path):
                os.remove(path)
            os.rmdir(work)
        except OSError:
            pass


def _finish(db: Session, pub: YoutubePublication, ch: YoutubeChannel, token: str, body: dict) -> None:
    s = get_settings()
    pub.youtube_video_id = str(body.get("id") or "")[:32] or None
    pub.upload_session_url, pub.progress = None, 95
    pub.bytes_uploaded = int(db.get(VideoAsset, pub.video_asset_id).size_bytes or pub.bytes_uploaded)
    _log(db, pub, "uploaded", f"Vídeo enviado ao YouTube (id {pub.youtube_video_id}).", http_status=200)
    if pub.thumbnail_asset_id and pub.youtube_video_id:
        thumb = db.get(VideoAsset, pub.thumbnail_asset_id)
        if thumb is not None and quota_used(db) + s.YOUTUBE_THUMBNAIL_QUOTA_COST <= s.YOUTUBE_UPLOAD_DAILY_QUOTA:
            tpath = tempfile.mktemp(suffix=".jpg")
            try:
                get_storage().get_file(thumb.storage_key, tpath)
                with open(tpath, "rb") as fh:
                    r = _http_thumbnail(token, pub.youtube_video_id, fh.read(), thumb.content_type or "image/jpeg")
                ok = r.status_code == 200
                pub.thumbnail_status = "applied" if ok else "failed"
                _log(db, pub, "thumbnail", "Thumbnail aplicada." if ok else
                     "O YouTube recusou a thumbnail personalizada (o canal pode precisar de verificação).",
                     outcome="ok" if ok else "error", http_status=r.status_code, quota=s.YOUTUBE_THUMBNAIL_QUOTA_COST if ok else 0)
            except (httpx.HTTPError, OSError):
                pub.thumbnail_status = "failed"
                _log(db, pub, "thumbnail", "Não foi possível enviar a thumbnail.", outcome="error")
            finally:
                if os.path.exists(tpath):
                    os.remove(tpath)
        else:
            pub.thumbnail_status = "skipped"
    pub.status, pub.progress, pub.published_at, pub.error_message = "published", 100, utcnow(), None
    if pub.project_id:
        p = db.get(VideoProject, pub.project_id)
        if p is not None:
            p.settings = {**(p.settings or {}), "youtube_video_id": pub.youtube_video_id}
    notifications.notify(db, pub.user_id, "youtube_publication", "Vídeo enviado ao YouTube",
                         f"{pub.title} foi enviado para {ch.title} ({pub.visibility}).", link="/app/youtube/publicacoes",
                         dedupe_key=f"yt_pub_ok:{pub.id}")


# ---------- tarefas periódicas ----------
def due_ids(db: Session) -> list[uuid.UUID]:
    now = utcnow()
    ids = list(db.scalars(select(YoutubePublication.id).where(
        YoutubePublication.status == "scheduled", YoutubePublication.scheduled_at <= now,
        YoutubePublication.confirmed_at.is_not(None)).limit(50)))
    stale = list(db.scalars(select(YoutubePublication.id).where(
        YoutubePublication.status.in_(("preparing", "uploading")), YoutubePublication.updated_at < now - STALE_UPLOAD).limit(20)))
    return ids + stale


def process_due() -> int:
    """Libera agendamentos vencidos (já confirmados) e retoma envios interrompidos."""
    from app.core.db import SessionLocal

    if not yt.status()["available"]:
        return 0
    with SessionLocal() as db:
        ids = due_ids(db)
        for pid in ids:
            pub = db.get(YoutubePublication, pid)
            if pub.status == "scheduled":
                pub.status = "preparing"
        db.commit()
    for pid in ids:
        enqueue(pid)
    return len(ids)


def enqueue(pub_id) -> None:
    from app.workers.tasks import youtube_upload_task

    youtube_upload_task.delay(str(pub_id))


# ---------- serialização ----------
def serialize(db: Session, pub: YoutubePublication) -> dict:
    ch = db.get(YoutubeChannel, pub.channel_id) if pub.channel_id else None
    video = db.get(VideoAsset, pub.video_asset_id) if pub.video_asset_id else None
    project = db.get(VideoProject, pub.project_id) if pub.project_id else None
    thumbs = _project_thumbs(db, pub.project_id) if pub.project_id else []
    url = prod._url
    return {
        "id": str(pub.id), "status": pub.status, "progress": pub.progress,
        "project": {"id": str(project.id), "title": project.title} if project else None,
        "channel": {"id": str(ch.id), "title": ch.title, "thumbnail_url": ch.thumbnail_url, "status": ch.status,
                    "can_upload": ch.status == "active" and yt.has_scope(db, ch, yt.SCOPE_UPLOAD)} if ch else None,
        "video": {"id": str(video.id), "kind": video.kind, "is_mock": video.is_mock, "url": url(db, video.id),
                  "duration_seconds": video.duration_seconds, "size_bytes": video.size_bytes} if video else None,
        "thumbnail_asset_id": str(pub.thumbnail_asset_id) if pub.thumbnail_asset_id else None,
        "thumbnail_url": url(db, pub.thumbnail_asset_id) if pub.thumbnail_asset_id else None,
        "thumbnails": [{"id": str(t.id), "url": url(db, t.id)} for t in thumbs],
        "title": pub.title, "description": pub.description, "tags": pub.tags or [], "visibility": pub.visibility,
        "scheduled_at": _aware(pub.scheduled_at).isoformat() if pub.scheduled_at else None,
        "options": {**DEFAULT_OPTIONS, **(pub.options or {})},
        "review": pub.review or {}, "fingerprint": fingerprint(pub) if pub.status == "awaiting_approval" else None,
        "confirmed_at": pub.confirmed_at.isoformat() if pub.confirmed_at else None,
        "can_retry": pub.status == "failed" and bool(pub.confirmed_at) and pub.confirmed_fingerprint == fingerprint(pub),
        "resumable": bool(pub.upload_session_url), "bytes_uploaded": pub.bytes_uploaded, "attempts": pub.attempts,
        "youtube_video_id": pub.youtube_video_id,
        "youtube_url": f"https://www.youtube.com/watch?v={pub.youtube_video_id}" if pub.youtube_video_id else None,
        "thumbnail_status": pub.thumbnail_status,
        "published_at": pub.published_at.isoformat() if pub.published_at else None,
        "error_message": pub.error_message,
        "created_at": pub.created_at.isoformat() if pub.created_at else None,
        "updated_at": pub.updated_at.isoformat() if pub.updated_at else None,
    }


def history(db: Session, pub: YoutubePublication) -> list[dict]:
    rows = db.scalars(select(YoutubeUploadAttempt).where(YoutubeUploadAttempt.publication_id == pub.id)
                      .order_by(YoutubeUploadAttempt.created_at.desc()).limit(100))
    return [{"id": str(a.id), "action": a.action, "outcome": a.outcome, "http_status": a.http_status, "message": a.message,
             "created_at": a.created_at.isoformat()} for a in rows]
