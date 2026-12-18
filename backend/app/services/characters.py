"""Imagem de referência dos personagens: enviada pelo usuário, guardada no armazenamento e repassada ao provedor
de imagens em cada cena em que o personagem aparece (consistência visual entre as cenas)."""
import io
import logging
import os
import tempfile
import uuid

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import UserInputError
from app.models import VideoAsset, VideoCharacter
from app.providers import registry

MAX_REFERENCE_MB = 10
MAX_SIDE = 1536  # suficiente para semelhança; mantém o envio ao provedor pequeno
KIND = "character_ref"
log = logging.getLogger(__name__)


def reference_url(db: Session, c: VideoCharacter) -> str | None:
    a = db.get(VideoAsset, c.reference_asset_id) if c.reference_asset_id else None
    return registry.get_storage().signed_url(a.storage_key, get_settings().SIGNED_URL_TTL_SECONDS) if a else None


def serialize(db: Session, c: VideoCharacter) -> dict:
    return {"id": c.id, "name": c.name, "description": c.description, "visual_traits": c.visual_traits, "voice": c.voice,
            "created_at": c.created_at, "reference_url": reference_url(db, c)}


def _drop(db: Session, asset_id) -> list[str]:
    """Remove o registro na transação atual e devolve a chave do arquivo, apagado só depois do commit."""
    a = db.get(VideoAsset, asset_id) if asset_id else None
    if a is None:
        return []
    db.delete(a)
    return [a.storage_key]


def commit(db: Session, *, stale: list[str] = (), created: list[str] = ()) -> None:
    """Grava a alteração e só então apaga os arquivos substituídos. Se a gravação falhar, a referência anterior
    continua válida (arquivo intacto) e o arquivo recém-enviado é descartado."""
    storage = registry.get_storage()
    try:
        db.commit()
    except Exception:
        db.rollback()
        for key in created:
            try:
                storage.delete(key)
            except Exception:  # noqa: BLE001
                log.exception("Falha ao descartar o arquivo enviado %s", key)
        raise
    for key in stale:
        try:
            storage.delete(key)
        except Exception:  # noqa: BLE001
            log.exception("Falha ao apagar a referência substituída %s", key)


def set_reference(db: Session, c: VideoCharacter, file: UploadFile) -> tuple[VideoAsset, list[str]]:
    """Grava o novo arquivo e troca a referência na transação. Devolve (novo asset, chaves a apagar após o commit)."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    data = io.BytesIO()
    while chunk := file.file.read(1024 * 1024):
        data.write(chunk)
        if data.tell() > MAX_REFERENCE_MB * 1024 * 1024:
            raise UserInputError(f"Imagens até {MAX_REFERENCE_MB} MB.", code="file_too_large")
    raw = data.getvalue()
    if not raw:
        raise UserInputError("Arquivo vazio.", code="empty_file")
    try:
        Image.MAX_IMAGE_PIXELS = 40_000_000
        with Image.open(io.BytesIO(raw)) as probe:
            probe.verify()
        img = Image.open(io.BytesIO(raw))
        fmt = img.format
        img = ImageOps.exif_transpose(img)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError):
        raise UserInputError("Formato não suportado. Envie PNG, JPG ou WEBP.", code="bad_image") from None
    if fmt not in ("PNG", "JPEG", "WEBP"):
        raise UserInputError("Formato não suportado. Envie PNG, JPG ou WEBP.", code="bad_image")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    if img.mode in ("RGBA", "LA", "P"):  # transparência sobre fundo branco (JPEG não tem canal alfa)
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        img = bg
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=90)  # metadados (EXIF/GPS) descartados
    out = buf.getvalue()
    key = f"users/{c.user_id}/characters/{c.id}/{uuid.uuid4().hex}.jpg"
    with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as tmp:
        tmp.write(out)
    try:
        registry.get_storage().put_file(tmp.name, key, "image/jpeg")
    finally:
        os.remove(tmp.name)
    a = VideoAsset(user_id=c.user_id, project_id=None, kind=KIND, storage_key=key, content_type="image/jpeg",
                   size_bytes=len(out), width=img.width, height=img.height,
                   meta={"role": "character_reference", "character_id": str(c.id)})
    db.add(a)
    db.flush()
    old, c.reference_asset_id = c.reference_asset_id, a.id
    return a, _drop(db, old)


def remove_reference(db: Session, c: VideoCharacter) -> list[str]:
    old, c.reference_asset_id = c.reference_asset_id, None
    return _drop(db, old)


def reference_paths(db: Session, user_id, character_ids, work: str, limit: int = 4) -> list[tuple[str, str]]:
    """Baixa para a pasta do job as referências dos personagens da cena (do próprio usuário), na ordem da cena.
    Devolve (nome do personagem, caminho): o nome identifica cada imagem para o provedor."""
    ids = []
    for cid in character_ids or []:
        try:
            ids.append(uuid.UUID(str(cid)))
        except ValueError:
            continue
    if not ids:
        return []
    chars = {c.id: c for c in db.scalars(select(VideoCharacter).where(VideoCharacter.user_id == user_id,
                                                                       VideoCharacter.id.in_(ids)))}
    storage, out = registry.get_storage(), []
    for cid in ids:
        c = chars.get(cid)
        a = db.get(VideoAsset, c.reference_asset_id) if c and c.reference_asset_id else None
        if a is None or a.user_id != user_id:
            continue
        path = os.path.join(work, f"charref_{a.id}{os.path.splitext(a.storage_key)[1] or '.jpg'}")
        if not os.path.exists(path):  # várias cenas com o mesmo personagem: baixa uma vez por job
            storage.get_file(a.storage_key, path)
        out.append((c.name, path))
        if len(out) >= limit:
            break
    return out
