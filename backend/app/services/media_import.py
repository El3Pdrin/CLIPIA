"""Importação de vídeo de origem por link (YouTube / clipes da Twitch) para o fluxo de Criar Clipes.

Fluxo: validação do link → verificação de disponibilidade (oEmbed do YouTube / API Helix da Twitch) →
job `clips_import` (custo zero) → download pelo importador configurado → validação (formato, duração, tamanho)
→ VideoAsset `source`. Só depois disso o projeto segue o fluxo normal (orçamento → processamento).
Importação incompleta nunca cria asset nem conta como clipe gerado.
"""
import os
import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, ProviderNotConfigured, TechnicalError, UserInputError
from app.media import ffmpeg
from app.models import GenerationJob, User, VideoAsset, VideoProject, utcnow
from app.providers import registry
from app.services.jobs import add_log, create_job, set_stage

YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
TWITCH_SLUG = re.compile(r"^[A-Za-z0-9_-]{3,120}$")
YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "www.youtu.be"}
TWITCH_HOSTS = {"twitch.tv", "www.twitch.tv", "m.twitch.tv", "clips.twitch.tv"}
CONTENT_TYPES = {".mp4": "video/mp4", ".webm": "video/webm", ".mkv": "video/x-matroska", ".mov": "video/quicktime"}
PLATFORM_LABEL = {"youtube": "YouTube", "twitch": "Twitch"}


@dataclass
class SourceRef:
    platform: str  # youtube | twitch
    video_id: str
    url: str  # URL canônica


def parse_url(raw: str, expected: str | None = None) -> SourceRef:
    """Valida o link e normaliza. Mensagens explicam o motivo quando o link não é compatível."""
    raw = (raw or "").strip()
    if not raw:
        raise UserInputError("Informe o link do vídeo", code="invalid_url")
    if not re.match(r"^https?://", raw, re.I):
        raw = "https://" + raw
    try:
        u = urlparse(raw)
    except ValueError as e:
        raise UserInputError("Link inválido", code="invalid_url") from e
    host = (u.hostname or "").lower()
    parts = [p for p in u.path.split("/") if p]
    ref: SourceRef | None = None

    if host in YT_HOSTS:
        vid = None
        if host.endswith("youtu.be"):
            vid = parts[0] if parts else None
        elif parts[:1] == ["watch"]:
            vid = (parse_qs(u.query).get("v") or [None])[0]
        elif len(parts) >= 2 and parts[0] in ("shorts", "live", "embed", "v"):
            vid = parts[1]
        elif parts[:1] == ["playlist"]:
            raise UserInputError("Links de playlist não são suportados. Use o link de um vídeo específico.", code="import_unsupported")
        else:
            raise UserInputError("Use o link de um vídeo do YouTube (ex.: youtube.com/watch?v=… ou youtu.be/…). "
                                 "Links de canal ou de página não são suportados.", code="import_unsupported")
        if not vid or not YT_ID.match(vid):
            raise UserInputError("Não foi possível identificar o vídeo neste link do YouTube.", code="invalid_url")
        ref = SourceRef("youtube", vid, f"https://www.youtube.com/watch?v={vid}")

    elif host in TWITCH_HOSTS:
        slug = None
        if host == "clips.twitch.tv":
            slug = parts[0] if parts and parts[0] != "embed" else (parse_qs(u.query).get("clip") or [None])[0]
        elif len(parts) >= 3 and parts[1] == "clip":
            slug = parts[2]
        elif parts[:1] == ["videos"]:
            raise UserInputError("Somente clipes da Twitch são suportados. VODs (twitch.tv/videos/…) não podem ser importados; "
                                 "crie um clipe do trecho desejado na Twitch e use o link dele.", code="import_unsupported")
        else:
            raise UserInputError("Use o link de um clipe da Twitch (ex.: clips.twitch.tv/… ou twitch.tv/canal/clip/…). "
                                 "Canais e transmissões ao vivo não podem ser importados.", code="import_unsupported")
        if not slug or not TWITCH_SLUG.match(slug):
            raise UserInputError("Não foi possível identificar o clipe neste link da Twitch.", code="invalid_url")
        ref = SourceRef("twitch", slug, f"https://clips.twitch.tv/{slug}")

    if not ref:
        raise UserInputError("Link não suportado. Use um link de vídeo do YouTube ou de clipe da Twitch.", code="import_unsupported")
    if expected and ref.platform != expected:
        raise UserInputError(f"Este link é do {PLATFORM_LABEL[ref.platform]}. Selecione a opção {PLATFORM_LABEL[ref.platform]}.",
                             code="platform_mismatch")
    return ref


# ---------- Verificação de disponibilidade (sem baixar) ----------
_twitch_token: dict = {"value": None, "exp": 0.0}
_twitch_lock = threading.Lock()


def _twitch_app_token(client: httpx.Client) -> str:
    s = get_settings()
    with _twitch_lock:
        if _twitch_token["value"] and _twitch_token["exp"] > time.time() + 60:
            return _twitch_token["value"]
        r = client.post("https://id.twitch.tv/oauth2/token", data={
            "client_id": s.TWITCH_CLIENT_ID, "client_secret": s.TWITCH_CLIENT_SECRET, "grant_type": "client_credentials"})
        if r.status_code != 200:
            raise TechnicalError("Falha ao autenticar na API da Twitch", code="twitch_auth", provider="twitch")
        data = r.json()
        _twitch_token.update(value=data["access_token"], exp=time.time() + float(data.get("expires_in", 3600)))
        return _twitch_token["value"]


def fetch_metadata(ref: SourceRef) -> dict:
    """Confirma que o conteúdo existe e é público. Retorna título/autor/miniatura (quando disponíveis)."""
    s = get_settings()
    out = {"platform": ref.platform, "video_id": ref.video_id, "url": ref.url, "title": None, "author": None,
           "thumbnail_url": None, "duration_seconds": None, "verified": False}
    try:
        with httpx.Client(timeout=8, follow_redirects=True, headers={"User-Agent": "CLIPIA/1.0"}) as client:
            if ref.platform == "youtube":
                r = client.get("https://www.youtube.com/oembed", params={"url": ref.url, "format": "json"})
                if r.status_code in (401, 403):
                    raise UserInputError("Este vídeo é privado ou o dono restringiu o compartilhamento; não é possível importar.",
                                         code="import_unavailable")
                if r.status_code in (400, 404):
                    raise UserInputError("Vídeo do YouTube não encontrado ou removido.", code="import_unavailable")
                if r.status_code == 200:
                    d = r.json()
                    out.update(title=d.get("title"), author=d.get("author_name"), verified=True,
                               thumbnail_url=f"https://i.ytimg.com/vi/{ref.video_id}/hqdefault.jpg")
            elif s.TWITCH_CLIENT_ID and s.TWITCH_CLIENT_SECRET:
                token = _twitch_app_token(client)
                r = client.get("https://api.twitch.tv/helix/clips", params={"id": ref.video_id},
                               headers={"Client-Id": s.TWITCH_CLIENT_ID, "Authorization": f"Bearer {token}"})
                if r.status_code == 200:
                    items = r.json().get("data") or []
                    if not items:
                        raise UserInputError("Clipe da Twitch não encontrado ou removido.", code="import_unavailable")
                    d = items[0]
                    out.update(title=d.get("title"), author=d.get("broadcaster_name"), thumbnail_url=d.get("thumbnail_url"),
                               duration_seconds=d.get("duration"), verified=True)
    except httpx.HTTPError:
        pass  # verificação prévia indisponível: o importador valida novamente durante a importação
    return out


# ---------- Início e execução da importação ----------
def ensure_available(db: Session) -> None:
    registry.assert_enabled(db, "media_import", "storage")
    if not registry.get_media_import().configured():
        raise ProviderNotConfigured("Importação por link aguardando configuração no servidor. Envie o arquivo pelo computador.")


def start_import(db: Session, user: User, project: VideoProject, url: str, platform: str, idem_key: str) -> tuple[GenerationJob, bool]:
    ref = parse_url(url, expected=platform)
    ensure_available(db)
    busy = db.scalar(select(GenerationJob.id).where(GenerationJob.project_id == project.id,
                                                    GenerationJob.status.in_(("queued", "running"))))
    if busy:
        raise Conflict("Já existe um processamento em andamento neste projeto. Aguarde a conclusão.", code="project_busy")
    meta = fetch_metadata(ref)
    importer = registry.get_media_import()
    return create_job(
        db, user=user, project=project, type_="clips_import", cost=0, idem_key=idem_key, is_mock=importer.is_mock,
        params={"platform": ref.platform, "video_id": ref.video_id, "url": ref.url, "title": meta["title"],
                "author": meta["author"], "rights_confirmed_at": utcnow().isoformat()},
    )


def handle_import(db: Session, job: GenerationJob) -> None:
    s = get_settings()
    project = db.get(VideoProject, job.project_id)
    params = job.params
    work = Path(s.WORK_DIR) / str(job.id)
    work.mkdir(parents=True, exist_ok=True)
    importer = registry.get_media_import()
    label = PLATFORM_LABEL.get(params["platform"], params["platform"])
    try:
        set_stage(db, job, "validate", 5, f"Verificando vídeo no {label}")
        last = {"p": 0}

        def on_progress(frac: float) -> None:
            p = 10 + int(70 * frac)
            if p - last["p"] >= 5:
                last["p"] = p
                set_stage(db, job, "download", p, f"Baixando vídeo ({int(frac * 100)}%)")

        set_stage(db, job, "download", 10, f"Importando do {label}")
        f = importer.download(params["url"], params["platform"], str(work), max_bytes=s.MAX_UPLOAD_MB * 1024 * 1024,
                              max_seconds=s.MAX_UPLOAD_MINUTES * 60, on_progress=on_progress)
        if f.ext not in CONTENT_TYPES:
            raise UserInputError("O formato do vídeo baixado não é suportado.", code="invalid_format")

        set_stage(db, job, "probe", 85, "Validando vídeo importado")
        size = os.path.getsize(f.path)
        meta = {"origin": params["platform"], "source_url": params["url"], "video_id": params["video_id"],
                "original_name": (f.title or params.get("title") or label)[:200], "author": params.get("author") or f.meta.get("uploader"),
                "rights_confirmed_at": params.get("rights_confirmed_at"), "import_job_id": str(job.id), "importer": importer.name}
        if ffmpeg.available():
            info = ffmpeg.probe(f.path)
            meta["has_audio"] = info["has_audio"]
        else:  # somente no modo mock, sem FFmpeg local
            info = {"duration": f.duration or 60.0, "width": 1920, "height": 1080}
            meta["duration_estimated"] = True
        if info["duration"] <= 0:
            raise UserInputError("Não foi possível ler a duração do vídeo importado", code="invalid_media")
        if info["duration"] > s.MAX_UPLOAD_MINUTES * 60:
            raise UserInputError(f"Vídeo excede {s.MAX_UPLOAD_MINUTES} minutos", code="too_long")
        if size > s.MAX_UPLOAD_MB * 1024 * 1024:
            raise UserInputError(f"Vídeo excede {s.MAX_UPLOAD_MB} MB", code="file_too_large")

        set_stage(db, job, "store", 92, "Salvando vídeo no projeto")
        asset_id = uuid.uuid4()
        key = f"users/{job.user_id}/projects/{project.id}/source/{asset_id}{f.ext}"
        registry.get_storage().put_file(f.path, key, CONTENT_TYPES[f.ext])
        db.add(VideoAsset(id=asset_id, user_id=job.user_id, project_id=project.id, kind="source", storage_key=key,
                          content_type=CONTENT_TYPES[f.ext], size_bytes=size, duration_seconds=info["duration"],
                          width=info["width"], height=info["height"], is_mock=importer.is_mock, meta=meta))
        project.settings = {**(project.settings or {}), "source_asset_id": str(asset_id)}
        project.status = "uploaded"
        job.output_asset_id = asset_id
        job.result = {"source_asset_id": str(asset_id), "title": meta["original_name"]}
        add_log(job, "store", "Vídeo importado", provider=importer.name, mode="mock" if importer.is_mock else "live")
        db.flush()
    except ffmpeg.RenderError as e:
        raise UserInputError("O arquivo importado não é um vídeo válido.", code="invalid_media") from e
    finally:
        shutil.rmtree(work, ignore_errors=True)
