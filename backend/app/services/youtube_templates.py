"""Moldes do Estúdio YouTube: presets reutilizáveis por canal (configuração, estrutura de roteiro e identidade visual).

Todas as configurações são validadas aqui (Pydantic) — o frontend nunca define estrutura livre no banco.
Imagens de identidade (logo, marca d'água) são revalidadas pelo conteúdo e reprocessadas (remove metadados).
"""
import io
import os
import tempfile
import uuid
from typing import Literal

from fastapi import UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFound, UserInputError
from app.models import VideoAsset, YoutubeChannel, YoutubeTemplate, YoutubeTemplateChannel, utcnow
from app.providers import registry

MAX_TEMPLATES = 100
MAX_LOGO_MB = 5
HEX = r"^#[0-9A-Fa-f]{6}$"

# Biblioteca de estilos de edição (a Fase 6 detalha as configurações de produção de cada um).
EDITING_STYLES = {
    "dinamico": "Dinâmico", "colagem": "Colagem", "sticker": "Sticker", "3d": "3D", "aurora": "Aurora", "glass": "Glass",
    "quadro_a_quadro": "Quadro a quadro", "pixel": "Pixel", "rpg": "RPG", "cartoon": "Cartoon", "anos_1930": "Anos 1930",
    "sitcom": "Sitcom", "sci_fi": "Sci-fi", "livro_pop_up": "Livro Pop-up", "keynote": "Keynote", "screencast": "Screencast",
    "terminal_ascii": "Terminal ASCII", "backrooms": "Backrooms",
}

SCRIPT_STEPS = {
    "hook": "Gancho", "intro": "Introdução", "context": "Contextualização", "development": "Desenvolvimento",
    "pace_changes": "Mudanças de ritmo", "curiosity": "Momentos de curiosidade", "conclusion": "Conclusão", "cta": "CTA",
}

Str = lambda n: Field("", max_length=n)  # noqa: E731


class Typography(BaseModel):
    heading: str = Field("Inter", max_length=60)
    body: str = Field("Inter", max_length=60)


class Captions(BaseModel):
    enabled: bool = True
    style: Literal["classica", "destaque_palavra", "karaoke", "caixa", "minimalista"] = "destaque_palavra"
    position: Literal["inferior", "centro", "superior"] = "inferior"
    size: Literal["pequena", "media", "grande"] = "media"
    color: str = Field("#FFFFFF", pattern=HEX)
    highlight_color: str = Field("#963FFF", pattern=HEX)
    uppercase: bool = False


class Music(BaseModel):
    enabled: bool = True
    mood: Literal["epica", "misteriosa", "calma", "energetica", "tensa", "inspiradora", "divertida", "corporativa"] = "misteriosa"
    volume: int = Field(20, ge=0, le=100)


class TemplateSettings(BaseModel):
    niche: str = Str(80)
    subniche: str = Str(80)
    audience: str = Str(300)
    language: str = Field("pt-BR", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    country: str = Field("BR", pattern=r"^[A-Z]{2}$")
    tone: Literal["informativo", "descontraido", "dramatico", "misterioso", "inspirador", "humoristico", "serio", "didatico"] = "informativo"
    narrative_style: Literal["documentario", "storytelling", "lista", "tutorial", "analise", "entrevista", "noticia"] = "storytelling"
    duration_seconds: int = Field(480, ge=15, le=3600)
    format: Literal["horizontal", "vertical"] = "horizontal"
    narration_type: Literal["ia", "propria", "sem_narracao"] = "ia"
    voice: str = Str(80)
    speech_rate: float = Field(1.0, ge=0.5, le=2.0)
    visual_style: Literal["realista", "cinematografico", "ilustrado", "anime", "3d", "minimalista", "colagem", "pixel_art"] = "cinematografico"
    editing_style: str | None = None
    thumbnail_style: Literal["rosto_expressivo", "texto_grande", "minimalista", "comparativo", "misterio", "colagem"] = "texto_grande"
    palette: list[str] = Field(default_factory=lambda: ["#070609", "#7628D9", "#B77AFF", "#FFFFFF"], max_length=8)
    typography: Typography = Field(default_factory=Typography)
    captions: Captions = Field(default_factory=Captions)
    music: Music = Field(default_factory=Music)
    transitions: Literal["corte_seco", "fade", "zoom", "deslize", "glitch", "whip_pan", "dinamicas"] = "dinamicas"
    cta: str = Str(300)
    notes: str = Str(3000)

    @field_validator("palette")
    @classmethod
    def _palette(cls, v: list[str]) -> list[str]:
        import re

        for c in v:
            if not re.fullmatch(HEX, c):
                raise ValueError("Cores devem estar no formato #RRGGBB")
        return v

    @field_validator("editing_style")
    @classmethod
    def _style(cls, v: str | None) -> str | None:
        import re

        if v and v not in EDITING_STYLES and not re.fullmatch(r"custom:[0-9a-fA-F-]{36}", v):
            raise ValueError("Estilo de edição desconhecido")
        return v or None


class ScriptStep(BaseModel):
    key: Literal["hook", "intro", "context", "development", "pace_changes", "curiosity", "conclusion", "cta"]
    enabled: bool = True
    instructions: str = Field("", max_length=1000)


class Identity(BaseModel):
    logo_asset_id: uuid.UUID | None = None
    watermark_asset_id: uuid.UUID | None = None
    watermark_position: Literal["superior_esquerdo", "superior_direito", "inferior_esquerdo", "inferior_direito"] = "inferior_direito"
    watermark_opacity: int = Field(70, ge=10, le=100)
    colors: list[str] = Field(default_factory=list, max_length=8)
    fonts: list[str] = Field(default_factory=list, max_length=4)
    graphic_elements: str = Str(1000)

    @field_validator("colors")
    @classmethod
    def _colors(cls, v: list[str]) -> list[str]:
        import re

        for c in v:
            if not re.fullmatch(HEX, c):
                raise ValueError("Cores devem estar no formato #RRGGBB")
        return v

    @field_validator("fonts")
    @classmethod
    def _fonts(cls, v: list[str]) -> list[str]:
        return [f.strip()[:60] for f in v if f.strip()]


def default_structure() -> list[dict]:
    return [ScriptStep(key=k).model_dump() for k in SCRIPT_STEPS]


def normalize_structure(steps: list[ScriptStep] | None) -> list[dict]:
    """Mantém a ordem fixa das etapas, sem duplicatas; etapas ausentes entram desativadas."""
    given = {s.key: s for s in (steps or [])}
    if not steps:
        return default_structure()
    return [(given.get(k) or ScriptStep(key=k, enabled=False)).model_dump() for k in SCRIPT_STEPS]


# ---------- acesso ----------
def get_owned(db: Session, user_id, template_id: uuid.UUID) -> YoutubeTemplate:
    t = db.get(YoutubeTemplate, template_id)
    if t is None or t.user_id != user_id or t.deleted_at is not None:
        raise NotFound("Molde não encontrado")
    return t


def _owned_channel_ids(db: Session, user_id, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    ids = list(dict.fromkeys(ids))
    if not ids:
        return []
    found = set(db.scalars(select(YoutubeChannel.id).where(YoutubeChannel.id.in_(ids), YoutubeChannel.user_id == user_id,
                                                          YoutubeChannel.status != "disconnected")))
    if len(found) != len(ids):
        raise NotFound("Canal não encontrado")
    return ids


def _owned_asset(db: Session, user_id, asset_id) -> None:
    if asset_id is None:
        return
    a = db.get(VideoAsset, asset_id)
    if a is None or a.user_id != user_id or a.kind != "brand":
        raise NotFound("Imagem não encontrada")


def _check_style(db: Session, user_id, settings: TemplateSettings) -> None:
    """Estilo personalizado só pode ser usado pelo dono e depois de analisado."""
    if settings.editing_style and settings.editing_style.startswith("custom:"):
        from app.services import youtube_styles

        youtube_styles.resolve(db, user_id, settings.editing_style)


def channel_ids(db: Session, template_id) -> list[uuid.UUID]:
    return list(db.scalars(select(YoutubeTemplateChannel.channel_id).where(YoutubeTemplateChannel.template_id == template_id)))


def set_channels(db: Session, user_id, t: YoutubeTemplate, ids: list[uuid.UUID]) -> None:
    ids = _owned_channel_ids(db, user_id, ids)
    current = {c.channel_id: c for c in db.scalars(select(YoutubeTemplateChannel).where(YoutubeTemplateChannel.template_id == t.id))}
    for cid, link in current.items():
        if cid not in ids:
            db.delete(link)
            db.execute(update(YoutubeChannel).where(YoutubeChannel.id == cid, YoutubeChannel.default_template_id == t.id)
                       .values(default_template_id=None))
    for cid in ids:
        if cid not in current:
            db.add(YoutubeTemplateChannel(template_id=t.id, channel_id=cid))
    db.flush()


# ---------- CRUD ----------
def create(db: Session, user_id, name: str, settings: TemplateSettings, structure: list[ScriptStep] | None,
           identity: Identity, channels: list[uuid.UUID]) -> YoutubeTemplate:
    n = db.query(YoutubeTemplate).filter(YoutubeTemplate.user_id == user_id, YoutubeTemplate.deleted_at.is_(None)).count()
    if n >= MAX_TEMPLATES:
        raise UserInputError(f"Limite de {MAX_TEMPLATES} moldes atingido.", code="templates_limit")
    _owned_asset(db, user_id, identity.logo_asset_id)
    _owned_asset(db, user_id, identity.watermark_asset_id)
    _check_style(db, user_id, settings)
    t = YoutubeTemplate(user_id=user_id, name=name.strip(), settings=settings.model_dump(mode="json"),
                        script_structure=normalize_structure(structure), identity=identity.model_dump(mode="json"),
                        is_default=n == 0)
    db.add(t)
    db.flush()
    set_channels(db, user_id, t, channels)
    return t


def update_template(db: Session, user_id, t: YoutubeTemplate, data: dict) -> YoutubeTemplate:
    if data.get("name") is not None:
        t.name = data["name"].strip()
    if data.get("settings") is not None:
        _check_style(db, user_id, data["settings"])
        t.settings = data["settings"].model_dump(mode="json")
    if data.get("script_structure") is not None:
        t.script_structure = normalize_structure(data["script_structure"])
    if data.get("identity") is not None:
        ident: Identity = data["identity"]
        _owned_asset(db, user_id, ident.logo_asset_id)
        _owned_asset(db, user_id, ident.watermark_asset_id)
        t.identity = ident.model_dump(mode="json")
    if data.get("channel_ids") is not None:
        set_channels(db, user_id, t, data["channel_ids"])
    db.flush()
    return t


def duplicate(db: Session, user_id, t: YoutubeTemplate) -> YoutubeTemplate:
    n = db.query(YoutubeTemplate).filter(YoutubeTemplate.user_id == user_id, YoutubeTemplate.deleted_at.is_(None)).count()
    if n >= MAX_TEMPLATES:
        raise UserInputError(f"Limite de {MAX_TEMPLATES} moldes atingido.", code="templates_limit")
    copy = YoutubeTemplate(user_id=user_id, name=f"{t.name} (cópia)"[:120], settings=dict(t.settings),
                           script_structure=list(t.script_structure), identity=dict(t.identity), is_default=False)
    db.add(copy)
    db.flush()
    for cid in channel_ids(db, t.id):
        db.add(YoutubeTemplateChannel(template_id=copy.id, channel_id=cid))
    db.flush()
    return copy


def delete(db: Session, user_id, t: YoutubeTemplate) -> None:
    t.deleted_at = utcnow()
    was_default = t.is_default
    t.is_default = False
    db.execute(update(YoutubeChannel).where(YoutubeChannel.user_id == user_id, YoutubeChannel.default_template_id == t.id)
               .values(default_template_id=None))
    for link in db.scalars(select(YoutubeTemplateChannel).where(YoutubeTemplateChannel.template_id == t.id)):
        db.delete(link)
    db.flush()
    if was_default:
        nxt = db.scalar(select(YoutubeTemplate).where(YoutubeTemplate.user_id == user_id, YoutubeTemplate.deleted_at.is_(None))
                        .order_by(YoutubeTemplate.created_at))
        if nxt:
            nxt.is_default = True


def set_default(db: Session, user_id, t: YoutubeTemplate, channel_id: uuid.UUID | None) -> None:
    """Sem canal: molde padrão geral. Com canal: molde padrão daquele canal (associa se necessário)."""
    if channel_id is None:
        db.execute(update(YoutubeTemplate).where(YoutubeTemplate.user_id == user_id).values(is_default=False))
        t.is_default = True
        return
    _owned_channel_ids(db, user_id, [channel_id])
    if channel_id not in channel_ids(db, t.id):
        db.add(YoutubeTemplateChannel(template_id=t.id, channel_id=channel_id))
    db.execute(update(YoutubeChannel).where(YoutubeChannel.id == channel_id).values(default_template_id=t.id))
    db.flush()


# ---------- imagens de identidade ----------
def upload_brand_image(db: Session, user_id, file: UploadFile, slot: str) -> VideoAsset:
    from PIL import Image, UnidentifiedImageError

    max_bytes = MAX_LOGO_MB * 1024 * 1024
    data = io.BytesIO()
    while chunk := file.file.read(1024 * 1024):
        data.write(chunk)
        if data.tell() > max_bytes:
            raise UserInputError(f"Imagens até {MAX_LOGO_MB} MB.", code="file_too_large")
    raw = data.getvalue()
    if not raw:
        raise UserInputError("Arquivo vazio.", code="empty_file")
    try:
        Image.MAX_IMAGE_PIXELS = 40_000_000
        with Image.open(io.BytesIO(raw)) as probe:
            probe.verify()
        img = Image.open(io.BytesIO(raw))
        fmt = img.format
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError):
        raise UserInputError("Formato não suportado. Envie PNG, JPG ou WEBP.", code="bad_image") from None
    if fmt not in ("PNG", "JPEG", "WEBP"):
        raise UserInputError("Formato não suportado. Envie PNG, JPG ou WEBP.", code="bad_image")
    img.thumbnail((2048, 2048))
    buf = io.BytesIO()
    clean = img.convert("RGB" if fmt == "JPEG" else "RGBA")
    clean.save(buf, format="PNG" if fmt == "PNG" else fmt, **({"optimize": True} if fmt == "PNG" else {"quality": 90}))
    out = buf.getvalue()
    ext, ctype = {"PNG": (".png", "image/png"), "JPEG": (".jpg", "image/jpeg"), "WEBP": (".webp", "image/webp")}[fmt]
    key = f"brand/{user_id}/{uuid.uuid4().hex}{ext}"
    with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
        tmp.write(out)
        path = tmp.name
    try:
        registry.get_storage().put_file(path, key, ctype)
    finally:
        os.unlink(path)
    a = VideoAsset(user_id=user_id, kind="brand", storage_key=key, content_type=ctype, size_bytes=len(out),
                   width=clean.width, height=clean.height, meta={"slot": slot})
    db.add(a)
    db.flush()
    return a


# ---------- serialização ----------
def _asset_url(db: Session, asset_id) -> str | None:
    if not asset_id:
        return None
    a = db.get(VideoAsset, uuid.UUID(str(asset_id)))
    if a is None:
        return None
    return registry.get_storage().signed_url(a.storage_key, get_settings().SIGNED_URL_TTL_SECONDS)


def serialize(db: Session, t: YoutubeTemplate) -> dict:
    ident = dict(t.identity or {})
    ident["logo_url"] = _asset_url(db, ident.get("logo_asset_id"))
    ident["watermark_url"] = _asset_url(db, ident.get("watermark_asset_id"))
    default_for = list(db.scalars(select(YoutubeChannel.id).where(YoutubeChannel.default_template_id == t.id,
                                                                 YoutubeChannel.user_id == t.user_id)))
    return {
        "id": str(t.id), "name": t.name, "settings": t.settings, "script_structure": t.script_structure, "identity": ident,
        "is_default": t.is_default, "channel_ids": [str(c) for c in channel_ids(db, t.id)],
        "default_for_channel_ids": [str(c) for c in default_for],
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }
