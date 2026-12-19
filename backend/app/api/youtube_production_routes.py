"""Central de Produção do Estúdio YouTube (Produzir Vídeo)."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import current_user, idempotency_key
from app.core.errors import DomainError
from app.core import ratelimit
from app.core.ratelimit import limiter
from app.models import User, VideoProject, utcnow
from app.schemas import JobOut, QuoteOut
from app.services import credits, pricing
from app.services import youtube_production as prod
from app.services.jobs import enqueue

router = APIRouter(prefix="/youtube/productions", tags=["youtube-production"])


def _started(db: Session, job, created: bool) -> JobOut:
    if created:
        enqueue(job.id)
        db.refresh(job)
    return JobOut.model_validate(job)


def _thumb_edit_limit(user: User) -> None:
    """Composição de thumbnail no servidor é gratuita, mas consome CPU e armazenamento: limite por usuário."""
    if not ratelimit.hit(f"ytthumbedit:{user.id}", 60, 3600):
        raise HTTPException(429, "Muitas edições de thumbnail em pouco tempo. Aguarde alguns minutos.")


def _quote(db: Session, user: User, cost: int, items: list[dict]) -> QuoteOut:
    w = credits.get_wallet(db, user.id)
    return QuoteOut(credits=cost, breakdown=items, balance=w.balance, sufficient=w.balance >= cost)


class ToolIn(BaseModel):
    action: str = Field(max_length=30)
    instruction: str = Field("", max_length=1000)


class ApproveIn(BaseModel):
    step: str = Field(max_length=20)


class OrderIn(BaseModel):
    ids: list[uuid.UUID] = Field(max_length=prod.MAX_SCENES)


class NewSceneIn(BaseModel):
    after_id: uuid.UUID | None = None


class ThumbGenIn(BaseModel):
    count: int = Field(3, ge=1, le=4)
    prompt: str = Field("", max_length=500)


# ---------- lista e criação ----------
@router.get("")
def list_productions(user: User = Depends(current_user), db: Session = Depends(get_db),
                     limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0)):
    q = select(VideoProject).where(VideoProject.user_id == user.id, VideoProject.type == "youtube", VideoProject.deleted_at.is_(None))
    rows = db.scalars(q.order_by(VideoProject.updated_at.desc()).limit(limit + 1).offset(offset)).all()
    return {"items": [prod.serialize_summary(db, p) for p in rows[:limit]], "has_more": len(rows) > limit}


@router.get("/estimate", response_model=QuoteOut)
def estimate_new(duration_seconds: int = Query(480, ge=30, le=1800), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Custo estimado exibido no resumo antes de criar a produção."""
    fake = VideoProject(settings={"duration_seconds": duration_seconds})
    cost, items = prod.estimate(fake)
    return _quote(db, user, cost, items)


@router.get("/voices")
def voices(language: str = Query("pt-BR", max_length=10), user: User = Depends(current_user)):
    """Vozes do provedor de narração para o idioma; lista vazia = voz descrita em texto livre."""
    from app.providers import registry

    tts = registry.get_tts()
    return {"provider": tts.name, "language": language, "supported": tts.supports_language(language),
            "voices": tts.voices(language)}


@router.post("", status_code=201)
def create_production(body: prod.ProductionIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.create(db, user, body)
    db.commit()
    return prod.serialize(db, p)


@router.get("/{production_id}")
def get_production(production_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return prod.serialize(db, prod.get_owned(db, user.id, production_id))


@router.delete("/{production_id}", status_code=204)
def delete_production(production_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    if p.status == "processing":
        raise DomainError("Aguarde a etapa em andamento terminar antes de excluir.", code="production_busy")
    p.deleted_at = utcnow()
    db.commit()


# ---------- custos ----------
@router.get("/{production_id}/quote", response_model=QuoteOut)
def production_quote(production_id: uuid.UUID, step: Literal["auto", "script", "tool", "produce", "scene_image", "thumbnail", "metadata"],
                     count: int = Query(1, ge=1, le=4), scene_id: uuid.UUID | None = None,
                     user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    if step == "auto":
        cost, items = prod.estimate(p)
    elif step == "produce":
        cost, items = prod.produce_breakdown(db, p)
    elif step == "scene_image":
        sc = prod.get_scene(db, p, scene_id) if scene_id else None
        cost = prod._scene_price(p, sc) if sc else pricing.value("PRICE_YT_IMAGE_SCENE")
        label = "Nova imagem e animação com IA para 1 cena" if sc and prod._is_video(sc) else "Nova imagem para 1 cena"
        items = [{"item": label, "credits": cost}]
    else:
        key, label = {"script": ("PRICE_YT_SCRIPT", "Roteiro com IA"), "tool": ("PRICE_YT_SCRIPT_TOOL", "Ferramenta de roteiro"),
                      "thumbnail": ("PRICE_YT_THUMBNAIL", "Thumbnail"), "metadata": ("PRICE_YT_METADATA", "Títulos, descrição e tags")}[step]
        n = count if step == "thumbnail" else 1
        cost = pricing.value(key) * n
        items = [{"item": f"{label}" + (f" ×{n}" if n > 1 else ""), "credits": cost}]
    return _quote(db, user, cost, items)


# ---------- roteiro ----------
@router.post("/{production_id}/auto", response_model=JobOut, dependencies=[Depends(limiter("generate"))])
def run_auto(production_id: uuid.UUID, user: User = Depends(current_user), key: str = Depends(idempotency_key), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    return _started(db, *prod.start_auto(db, user, p, key))


@router.post("/{production_id}/script", response_model=JobOut, dependencies=[Depends(limiter("generate"))])
def generate_script(production_id: uuid.UUID, user: User = Depends(current_user), key: str = Depends(idempotency_key),
                    db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    return _started(db, *prod.start_script(db, user, p, key))


@router.post("/{production_id}/script/tool", response_model=JobOut, dependencies=[Depends(limiter("generate"))])
def script_tool(production_id: uuid.UUID, body: ToolIn, user: User = Depends(current_user), key: str = Depends(idempotency_key),
                db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    return _started(db, *prod.start_tool(db, user, p, body.action, body.instruction, key))


@router.put("/{production_id}/script")
def edit_script(production_id: uuid.UUID, body: prod.ScriptEdit, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    prod._assert_idle(p)
    prod.update_script_meta(p, body)
    db.commit()
    return prod.serialize(db, p)


@router.post("/{production_id}/approve")
def approve_step(production_id: uuid.UUID, body: ApproveIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    prod.approve(p, body.step)
    db.commit()
    return prod.serialize(db, p)


# ---------- cenas ----------
@router.post("/{production_id}/scenes", status_code=201)
def new_scene(production_id: uuid.UUID, body: NewSceneIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    after = prod.get_scene(db, p, body.after_id) if body.after_id else None
    prod.add_scene(db, p, after)
    db.commit()
    return prod.serialize(db, p)


@router.put("/{production_id}/scenes/order")
def order_scenes(production_id: uuid.UUID, body: OrderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    prod.reorder(db, p, body.ids)
    db.commit()
    return prod.serialize(db, p)


@router.patch("/{production_id}/scenes/{scene_id}")
def edit_scene(production_id: uuid.UUID, scene_id: uuid.UUID, body: prod.SceneIn, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    prod.update_scene(db, p, prod.get_scene(db, p, scene_id), body)
    db.commit()
    return prod.serialize(db, p)


@router.post("/{production_id}/scenes/{scene_id}/duplicate", status_code=201)
def duplicate_scene(production_id: uuid.UUID, scene_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    sc = prod.get_scene(db, p, scene_id)
    prod.add_scene(db, p, sc, copy_of=sc)
    db.commit()
    return prod.serialize(db, p)


@router.delete("/{production_id}/scenes/{scene_id}")
def remove_scene(production_id: uuid.UUID, scene_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    prod.delete_scene(db, p, prod.get_scene(db, p, scene_id))
    db.commit()
    return prod.serialize(db, p)


@router.post("/{production_id}/scenes/{scene_id}/media", dependencies=[Depends(limiter("upload"))])
def scene_media(production_id: uuid.UUID, scene_id: uuid.UUID, file: UploadFile = File(...), user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    prod.replace_scene_media(db, user, p, prod.get_scene(db, p, scene_id), file)
    db.commit()
    return prod.serialize(db, p)


@router.post("/{production_id}/scenes/{scene_id}/regenerate", response_model=JobOut, dependencies=[Depends(limiter("generate"))])
def regenerate_scene(production_id: uuid.UUID, scene_id: uuid.UUID, user: User = Depends(current_user),
                     key: str = Depends(idempotency_key), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    return _started(db, *prod.start_scene_image(db, user, p, prod.get_scene(db, p, scene_id), key))


# ---------- áudio e exportação ----------
@router.patch("/{production_id}/audio")
def audio_settings(production_id: uuid.UUID, body: prod.AudioSettings, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    prod.update_audio(db, p, body)
    db.commit()
    return prod.serialize(db, p)


@router.post("/{production_id}/music", dependencies=[Depends(limiter("upload"))])
def upload_music(production_id: uuid.UUID, file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    prod.upload_music(db, user, p, file)
    db.commit()
    return prod.serialize(db, p)


@router.post("/{production_id}/voice-preview", dependencies=[Depends(limiter("voicepreview"))])
def voice_preview(production_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    r = prod.voice_preview(db, user, p)
    db.commit()
    return r


@router.patch("/{production_id}/export")
def export_settings(production_id: uuid.UUID, body: prod.ExportSettings, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    prod.update_export(db, p, body)
    db.commit()
    return prod.serialize(db, p)


@router.post("/{production_id}/produce", response_model=JobOut, dependencies=[Depends(limiter("generate"))])
def produce(production_id: uuid.UUID, user: User = Depends(current_user), key: str = Depends(idempotency_key), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    return _started(db, *prod.start_produce(db, user, p, key))


# ---------- thumbnails ----------
@router.post("/{production_id}/thumbnails/generate", response_model=JobOut, dependencies=[Depends(limiter("generate"))])
def generate_thumbnails(production_id: uuid.UUID, body: ThumbGenIn, user: User = Depends(current_user),
                        key: str = Depends(idempotency_key), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    return _started(db, *prod.start_thumbnails(db, user, p, body.count, body.prompt, key))


@router.post("/{production_id}/thumbnails/from-scene/{scene_id}", status_code=201)
def thumbnail_from_scene(production_id: uuid.UUID, scene_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _thumb_edit_limit(user)
    p = prod.get_owned(db, user.id, production_id)
    prod.thumbnail_from_frame(db, p, prod.get_scene(db, p, scene_id))
    db.commit()
    return prod.serialize(db, p)


@router.post("/{production_id}/thumbnails/upload", status_code=201, dependencies=[Depends(limiter("upload"))])
def thumbnail_upload(production_id: uuid.UUID, file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    prod.thumbnail_from_upload(db, user, p, file)
    db.commit()
    return prod.serialize(db, p)


@router.patch("/{production_id}/thumbnails/{thumb_id}")
def thumbnail_edit(production_id: uuid.UUID, thumb_id: uuid.UUID, body: prod.ThumbDesign, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    _thumb_edit_limit(user)
    p = prod.get_owned(db, user.id, production_id)
    prod.edit_thumbnail(db, p, prod.get_thumbnail(db, p, thumb_id), body)
    db.commit()
    return prod.serialize(db, p)


@router.post("/{production_id}/thumbnails/{thumb_id}/select")
def thumbnail_select(production_id: uuid.UUID, thumb_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    t = prod.get_thumbnail(db, p, thumb_id)
    prod._settings(p, thumbnail_asset_id=str(t.id))
    p.thumbnail_asset_id = t.id
    db.commit()
    return prod.serialize(db, p)


# ---------- metadados ----------
@router.post("/{production_id}/metadata", response_model=JobOut, dependencies=[Depends(limiter("generate"))])
def generate_metadata(production_id: uuid.UUID, user: User = Depends(current_user), key: str = Depends(idempotency_key),
                      db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    return _started(db, *prod.start_metadata(db, user, p, key))


@router.patch("/{production_id}/metadata")
def edit_metadata(production_id: uuid.UUID, body: prod.MetadataEdit, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = prod.get_owned(db, user.id, production_id)
    prod._assert_idle(p)
    prod.update_metadata(db, p, body)
    db.commit()
    return prod.serialize(db, p)


# ---------- integração com Criar Clipes ----------
@router.post("/{production_id}/clips", status_code=201)
def to_clips(production_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Cria (ou reabre) um projeto de clipes com o vídeo final, sem novo upload e sem cobrança."""
    from app.models import VideoAsset
    from app.services import clips

    p = prod.get_owned(db, user.id, production_id)
    render = db.scalar(select(VideoAsset).where(VideoAsset.project_id == p.id, VideoAsset.kind == "render")
                       .order_by(VideoAsset.created_at.desc()))
    if not render:
        raise DomainError("Finalize o vídeo (MP4) antes de transformá-lo em clipes", code="no_render")
    cp = clips.create_from_render(db, user, p, render)
    return {"project_id": str(cp.id)}
