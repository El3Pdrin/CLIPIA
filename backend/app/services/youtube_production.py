"""Central de Produção do Estúdio YouTube.

Produção = VideoProject(type="youtube"). O briefing (molde + estilo + escolhas do usuário) é congelado em
`settings.brief` no início, para que mudanças futuras no molde não alterem uma produção em andamento.

Etapas (cada uma é um GenerationJob cobrado da carteira única, com reembolso em falha técnica):
  yt_script       roteiro estruturado + cenas + verificação de qualidade (LLM)
  yt_script_tool  ferramentas de roteiro (expandir, resumir, alterar tom...)
  yt_produce      imagens das cenas pendentes + narração (com cache por cena) + render FFmpeg
  yt_scene_image  regenerar a imagem de uma única cena (sem refazer o vídeo)
  yt_thumbnail    variações de thumbnail geradas por IA + composição de texto/logo
  yt_metadata     títulos, descrição, hashtags e tags (SEO calculado localmente)
  yt_auto         modo automático: executa todas as etapas com custo confirmado antes
"""
import hashlib
import io
import json
import math
import os
import shutil
import tempfile
import uuid
from pathlib import Path

from fastapi import UploadFile
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, DomainError, NotFound, ProviderError, ProviderNotConfigured, TechnicalError, UserInputError
from app.media import ffmpeg
from app.models import (
    GenerationJob, User, VideoAsset, VideoCharacter, VideoProject, VideoScene, YoutubeChannel, YoutubeIdea, YoutubeTemplate,
)
from app.providers import registry
from app.services import animation, characters, pricing
from app.services import youtube_styles as styles
from app.services import youtube_templates as tpl
from app.services.jobs import add_cost, add_log, create_job, set_stage

KIND = "yt_scene"
MODES = ("automatic", "assisted", "custom")
ASPECTS = ("16:9", "9:16", "1:1")
MEDIA_TYPES = ("image", "video", "character", "environment", "graphic", "animated_text", "upload")
TRANSITIONS = ("corte_seco", "fade", "zoom", "deslize", "glitch", "whip_pan", "dinamicas")
SECONDS_PER_SCENE = 8
MAX_SCENES = 60
THUMB_W, THUMB_H = 1280, 720
THUMB_MAX_BYTES = 2 * 1024 * 1024  # limite atual do YouTube para thumbnails
TOOLS = ("regenerate", "expand", "summarize", "change_tone", "change_language", "change_duration", "improve_intro",
         "new_hooks", "create_cta", "check_repetitions", "grammar", "adapt_audience")


# ---------- validação do roteiro devolvido pelo LLM ----------
class YTScene(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = Field(min_length=1, max_length=120)
    narration: str = Field(min_length=1, max_length=2000)
    visual_prompt: str = Field(min_length=1, max_length=1500)
    duration_seconds: float = Field(ge=1, le=60)
    media_type: str = "image"
    transition: str = "fade"
    character_names: list[str] = Field(default_factory=list, max_length=6)


class YTScript(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = Field(min_length=1, max_length=160)
    summary: str = Field("", max_length=1000)
    sections: list[dict] = Field(default_factory=list, max_length=12)
    scenes: list[YTScene] = Field(min_length=1, max_length=MAX_SCENES)
    quality: dict = Field(default_factory=dict)


# ---------- utilidades ----------
def _work_dir(job_id) -> str:
    d = Path(get_settings().WORK_DIR) / f"yt-{job_id}"
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


def _minutes(seconds: float) -> int:
    return max(1, math.ceil(seconds / 60))


def scenes_of(db: Session, project: VideoProject) -> list[VideoScene]:
    return list(db.scalars(select(VideoScene).where(VideoScene.project_id == project.id, VideoScene.kind == KIND)
                           .order_by(VideoScene.index)))


def get_owned(db: Session, user_id, project_id: uuid.UUID) -> VideoProject:
    p = db.get(VideoProject, project_id)
    if p is None or p.user_id != user_id or p.type != "youtube" or p.deleted_at is not None:
        raise NotFound("Produção não encontrada")
    return p


def get_scene(db: Session, project: VideoProject, scene_id: uuid.UUID) -> VideoScene:
    sc = db.get(VideoScene, scene_id)
    if sc is None or sc.project_id != project.id or sc.kind != KIND:
        raise NotFound("Cena não encontrada")
    return sc


def _assert_idle(project: VideoProject) -> None:
    if project.status == "processing":
        raise DomainError("Aguarde a etapa em andamento terminar.", code="production_busy")


def _settings(project: VideoProject, **patch) -> None:
    project.settings = {**(project.settings or {}), **patch}


def has_render(db: Session, project: VideoProject) -> bool:
    return db.scalar(select(VideoAsset.id).where(VideoAsset.project_id == project.id, VideoAsset.kind.in_(("render", "manifest")))
                     .limit(1)) is not None


# ---------- criação ----------
class ProductionIn(BaseModel):
    channel_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    style_key: str | None = Field(None, max_length=60)
    idea_id: uuid.UUID | None = None
    theme: str = Field("", max_length=500)
    mode: str = "assisted"
    duration_seconds: int = Field(480, ge=30, le=1800)
    language: str = Field("pt-BR", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    voice: str = Field("", max_length=80)
    speech_rate: float = Field(1.0, ge=0.5, le=2.0)
    visual_style: str | None = Field(None, max_length=40)
    tone: str | None = Field(None, max_length=40)
    aspect: str | None = None
    character_ids: list[uuid.UUID] = Field(default_factory=list, max_length=6)
    extra: str = Field("", max_length=2000)


def _characters(db: Session, user_id, ids) -> list[VideoCharacter]:
    ids = [uuid.UUID(str(i)) for i in ids or []]
    if not ids:
        return []
    chars = list(db.scalars(select(VideoCharacter).where(VideoCharacter.user_id == user_id, VideoCharacter.id.in_(ids))))
    if len(chars) != len(set(ids)):
        raise NotFound("Personagem não encontrado")
    return chars


def create(db: Session, user: User, data: ProductionIn) -> VideoProject:
    if data.mode not in MODES:
        raise UserInputError("Modo de produção inválido.", code="bad_mode")
    if data.aspect and data.aspect not in ASPECTS:
        raise UserInputError("Formato inválido.", code="bad_aspect")
    channel = None
    if data.channel_id:
        channel = db.get(YoutubeChannel, data.channel_id)
        if channel is None or channel.user_id != user.id or channel.status == "disconnected":
            raise NotFound("Canal não encontrado")
    template = tpl.get_owned(db, user.id, data.template_id) if data.template_id else None
    if template is None and channel is not None and channel.default_template_id:
        t = db.get(YoutubeTemplate, channel.default_template_id)
        template = t if t and t.user_id == user.id and t.deleted_at is None else None
    theme = data.theme.strip()
    idea = None
    if data.idea_id:
        idea = db.get(YoutubeIdea, data.idea_id)
        if idea is None or idea.user_id != user.id or idea.deleted_at is not None:
            raise NotFound("Ideia não encontrada")
        theme = theme or idea.topic or idea.title
    if len(theme) < 3:
        raise UserInputError("Informe o tema do vídeo ou escolha uma ideia salva.", code="theme_required")
    base = dict((template.settings if template else tpl.TemplateSettings().model_dump(mode="json")) or {})
    style_key = data.style_key or base.get("editing_style")
    style = styles.resolve(db, user.id, style_key) if style_key else None
    chars = _characters(db, user.id, data.character_ids)
    brief = {
        **base,
        "duration_seconds": data.duration_seconds, "language": data.language, "voice": data.voice or base.get("voice", ""),
        "speech_rate": data.speech_rate,
        "visual_style": data.visual_style or (style["config"]["visual_style"] if style else base.get("visual_style")),
        "tone": data.tone or base.get("tone"), "extra": data.extra.strip(),
        "format": "vertical" if (data.aspect or "") == "9:16" else base.get("format", "horizontal"),
        "editing_style": style_key, "editing_style_label": style["label"] if style else None,
        "style_config": style["config"] if style else None,
        "script_structure": list(template.script_structure) if template else tpl.default_structure(),
        "identity": dict(template.identity) if template else {},
        "characters": [{"id": str(c.id), "name": c.name, "description": c.description, "visual_traits": c.visual_traits} for c in chars],
    }
    if style:  # o estilo define a aparência quando não houver ajuste explícito no molde
        c = style["config"]
        brief["captions"] = {**(brief.get("captions") or {}), **c["captions"]}
        brief["palette"] = brief.get("palette") or c["palette"]
        brief["transitions"] = c["transition"]
    aspect = data.aspect or ("9:16" if brief.get("format") == "vertical" else "16:9")
    project = VideoProject(
        user_id=user.id, type="youtube", title=theme[:200], status="draft",
        settings={"mode": data.mode, "theme": theme, "channel_id": str(channel.id) if channel else None,
                  "template_id": str(template.id) if template else None, "idea_id": str(idea.id) if idea else None,
                  "brief": brief, "aspect": aspect, "language": data.language, "duration_seconds": data.duration_seconds,
                  "approvals": {}, "export": {"aspect": aspect, "height": 1080, "fps": 30, "quality": "standard"},
                  "music": None, "metadata": None, "thumbnail_asset_id": None},
    )
    db.add(project)
    db.flush()
    if idea is not None and idea.status == "saved":
        idea.status = "in_production"
    return project


# ---------- custos ----------
def _scene_count(duration: int) -> int:
    return max(3, min(MAX_SCENES, round(duration / SECONDS_PER_SCENE)))


def _is_video(sc: VideoScene) -> bool:
    return (sc.meta or {}).get("media_type") == "video"


def _anim_seconds(project: VideoProject, sc: VideoScene) -> int:
    """A cena dura até o fim da narração: anima pelo maior entre a duração e a fala estimada (até 10 s), para não
    congelar o último quadro por muito tempo. Orçamento e cobrança usam este mesmo cálculo."""
    rate = float(((project.settings or {}).get("brief") or {}).get("speech_rate") or 1.0)
    return animation.seconds(max(float(sc.duration_seconds or SECONDS_PER_SCENE), _speech_seconds(sc, rate)))


def _scene_price(project: VideoProject, sc: VideoScene) -> int:
    """Imagem da cena; cena "vídeo" soma a animação com IA por segundo animado (mesmo preço do Vídeo 3D)."""
    return pricing.value("PRICE_YT_IMAGE_SCENE") + (animation.price(_anim_seconds(project, sc)) if _is_video(sc) else 0)


def _pending_images(scenes: list[VideoScene]) -> list[VideoScene]:
    return [s for s in scenes if (s.meta or {}).get("media_type") != "upload" and (not s.image_asset_id or "scene_image" in (s.dirty or []))]


def _audio_hash(sc: VideoScene, brief: dict) -> str:
    return hashlib.sha256(f"{sc.narration}|{brief.get('voice')}|{brief.get('language')}".encode()).hexdigest()[:24]


def _pending_audio(scenes: list[VideoScene], brief: dict) -> list[VideoScene]:
    """Narração só é (re)gerada — e cobrada — quando o texto, a voz ou o idioma mudaram."""
    return [s for s in scenes if (s.narration or "").strip() and (s.meta or {}).get("audio_hash") != _audio_hash(s, brief)]


# Ritmo médio de fala (PT-BR ~150 palavras/min ≈ 14 caracteres/s): base para cobrar narração e montagem pelo
# texto real, e não só pela duração informada na cena (a montagem estica a cena até o fim da narração).
SPEECH_CHARS_PER_SECOND = 14.0


def _speech_seconds(sc: VideoScene, rate: float = 1.0) -> float:
    return len((sc.narration or "").strip()) / (SPEECH_CHARS_PER_SECOND * max(rate, 0.1))


def _missing_media(scenes: list[VideoScene]) -> list[VideoScene]:
    """Cenas que a montagem não consegue usar: marcadas como 'upload' sem arquivo enviado."""
    return [s for s in scenes if (s.meta or {}).get("media_type") == "upload" and not s.image_asset_id]


def produce_breakdown(db: Session, project: VideoProject) -> tuple[int, list[dict]]:
    scenes = scenes_of(db, project)
    if not scenes:
        raise UserInputError("Gere ou escreva o roteiro antes de produzir.", code="no_script")
    if missing := _missing_media(scenes):
        # Validação antes de cobrar e gerar: sem isso a montagem falharia depois de gerar imagens e narração.
        raise UserInputError("Envie o arquivo das cenas marcadas como upload: "
                             + ", ".join(str(s.index + 1) for s in missing) + ".", code="missing_upload")
    brief = project.settings["brief"]
    rate = float(brief.get("speech_rate") or 1.0)
    items = []
    imgs = _pending_images(scenes)
    if imgs:
        items.append({"item": f"Elementos visuais ({len(imgs)} cena(s))", "credits": pricing.value("PRICE_YT_IMAGE_SCENE") * len(imgs)})
        if vids := [s for s in imgs if _is_video(s)]:
            secs = sum(_anim_seconds(project, s) for s in vids)
            items.append({"item": f"Animação com IA ({len(vids)} cena(s), {secs}s animados)",
                          "credits": sum(animation.price(_anim_seconds(project, s)) for s in vids)})
    aud = _pending_audio(scenes, brief)
    if aud:
        secs = sum(max(float(s.duration_seconds or 0), _speech_seconds(s)) for s in aud)  # áudio gerado: pelo texto
        items.append({"item": f"Narração (~{_minutes(secs)} min)", "credits": pricing.value("PRICE_YT_VOICE_PER_MINUTE") * _minutes(secs)})
    total_secs = sum(max(float(s.duration_seconds or 0), _speech_seconds(s, rate)) for s in scenes)  # vídeo final real
    items.append({"item": f"Montagem e render (~{_minutes(total_secs)} min)", "credits": pricing.value("PRICE_YT_RENDER_PER_MINUTE") * _minutes(total_secs)})
    return sum(i["credits"] for i in items), items


def estimate(project: VideoProject) -> tuple[int, list[dict]]:
    """Estimativa completa (modo automático e tela de resumo)."""
    return estimate_seconds(int(project.settings["duration_seconds"]))


def estimate_seconds(d: int) -> tuple[int, list[dict]]:
    n = _scene_count(d)
    m = _minutes(d)
    items = [
        {"item": "Roteiro com IA", "credits": pricing.value("PRICE_YT_SCRIPT")},
        {"item": f"Elementos visuais ({n} cenas)", "credits": pricing.value("PRICE_YT_IMAGE_SCENE") * n},
        {"item": f"Narração (~{m} min)", "credits": pricing.value("PRICE_YT_VOICE_PER_MINUTE") * m},
        {"item": f"Montagem e render (~{m} min)", "credits": pricing.value("PRICE_YT_RENDER_PER_MINUTE") * m},
        {"item": "Thumbnail", "credits": pricing.value("PRICE_YT_THUMBNAIL")},
        {"item": "Títulos, descrição e tags", "credits": pricing.value("PRICE_YT_METADATA")},
    ]
    return sum(i["credits"] for i in items), items


# ---------- provedores ----------
def _llm(db: Session):
    registry.assert_enabled(db, "llm")
    llm = registry.get_llm()
    if not llm.configured():
        raise ProviderNotConfigured("Roteiro (IA) aguardando configuração")
    return llm


def _media_providers(db: Session) -> bool:
    registry.assert_enabled(db, "image", "tts", "storage")
    img, tts, anim = registry.get_image(), registry.get_tts(), registry.get_animation()
    for p in (img, tts):
        if not p.configured():
            raise ProviderNotConfigured(f"{getattr(p, 'label', p.name)} aguardando configuração")
    if not ffmpeg.available() and get_settings().AI_PROVIDER_MODE != "mock":
        raise ProviderNotConfigured("Render (FFmpeg) aguardando configuração no servidor")
    return img.is_mock or tts.is_mock or (anim.configured() and anim.is_mock)


def _assert_animation(db: Session, user_id) -> None:
    """Cenas do tipo "vídeo" usam o mesmo provedor de animação do módulo Criar Vídeo 3D; sem ele, nada é cobrado."""
    animation.assert_refusal_limit(db, user_id)
    registry.assert_enabled(db, "animation")
    anim = registry.get_animation()
    if not anim.configured():
        raise ProviderNotConfigured(f"{getattr(anim, 'label', anim.name)} aguardando configuração (cenas animadas)")


def _existing(db: Session, user: User, key: str):
    """Repetição com a mesma Idempotency-Key devolve o job original (nunca cobra duas vezes)."""
    if not key:
        return None
    return db.scalar(select(GenerationJob).where(GenerationJob.user_id == user.id, GenerationJob.idempotency_key == key[:100]))


def _job(db, user, project, type_, cost, params, key, is_mock):
    # Trava a linha da produção (Postgres) para que dois pedidos simultâneos não criem dois jobs nem reservem créditos em dobro.
    db.execute(select(VideoProject.id).where(VideoProject.id == project.id).with_for_update())
    db.refresh(project)
    _assert_idle(project)
    running = db.scalar(select(GenerationJob.id).where(GenerationJob.project_id == project.id,
                                                       GenerationJob.status.in_(("queued", "running"))).limit(1))
    if running is not None:
        raise Conflict("Já existe uma etapa em andamento nesta produção. Aguarde a conclusão.")
    params = {**params, "prev_status": project.status}
    return create_job(db, user=user, project=project, type_=type_, cost=cost, params=params, idem_key=key, is_mock=is_mock)


# ---------- roteiro ----------
def start_script(db: Session, user: User, project: VideoProject, key: str):
    if (prev := _existing(db, user, key)) is not None:
        return prev, False
    llm = _llm(db)
    return _job(db, user, project, "yt_script", pricing.value("PRICE_YT_SCRIPT"), {}, key, llm.is_mock)


def start_tool(db: Session, user: User, project: VideoProject, action: str, instruction: str, key: str):
    if (prev := _existing(db, user, key)) is not None:
        return prev, False
    if action not in TOOLS:
        raise UserInputError("Ferramenta inválida.", code="bad_tool")
    if not project.script:
        raise UserInputError("Gere ou escreva o roteiro antes.", code="no_script")
    llm = _llm(db)
    return _job(db, user, project, "yt_script_tool", pricing.value("PRICE_YT_SCRIPT_TOOL"),
                {"action": action, "instruction": instruction.strip()[:1000]}, key, llm.is_mock)


def _validate_script(raw: dict, provider: str, scene_limit: int | None = None) -> YTScript:
    try:
        script = YTScript.model_validate(raw)
    except ValidationError as e:
        raise ProviderError(f"Roteiro retornado pela IA é inválido: {e.error_count()} erro(s)", provider=provider, stage="validate") from e
    if scene_limit and len(script.scenes) > scene_limit:  # custo já confirmado: nunca gerar mais cenas que o orçado
        extra = script.scenes[scene_limit - 1:]
        last = extra[0].model_copy(update={"narration": " ".join(s.narration for s in extra)[:2000],
                                           "duration_seconds": min(60, sum(s.duration_seconds for s in extra))})
        script.scenes = script.scenes[:scene_limit - 1] + [last]
    return script


def _save_script(db: Session, project: VideoProject, script: YTScript, replace: bool) -> None:
    brief = project.settings["brief"]
    by_name = {c["name"].lower(): c["id"] for c in brief.get("characters", [])}
    old = scenes_of(db, project)
    rendered = has_render(db, project)
    if replace:
        for sc in old:
            db.delete(sc)
        db.flush()
        old = []
    olds = {sc.index: sc for sc in old}
    for i, s in enumerate(script.scenes):
        meta = {"media_type": s.media_type if s.media_type in MEDIA_TYPES else "image",
                "transition": s.transition if s.transition in TRANSITIONS else "fade"}
        cids = [by_name[n.lower()] for n in s.character_names if n.lower() in by_name]
        sc = olds.get(i)
        if sc is None:
            db.add(VideoScene(project_id=project.id, kind=KIND, index=i, title=s.title, narration=s.narration, caption=s.narration,
                              visual_prompt=s.visual_prompt, duration_seconds=s.duration_seconds, character_ids=cids,
                              status="draft", dirty=["scene_image"], meta=meta))
            continue
        dirty = set(sc.dirty or [])
        if sc.visual_prompt != s.visual_prompt:
            dirty.add("scene_image")
        if rendered:
            dirty.add("render")
        sc.meta = {**(sc.meta or {}), **meta}
        sc.title, sc.visual_prompt, sc.duration_seconds, sc.character_ids = s.title, s.visual_prompt, s.duration_seconds, cids
        sc.caption = s.narration if sc.caption in (None, "", sc.narration) else sc.caption
        sc.narration, sc.dirty = s.narration, sorted(dirty)
    for idx, sc in olds.items():
        if idx >= len(script.scenes):
            db.delete(sc)
    project.script = {"title": script.title, "summary": script.summary, "sections": script.sections, "quality": script.quality}
    if project.title == project.settings.get("theme", "")[:200]:
        project.title = script.title[:200]
    approvals = dict(project.settings.get("approvals") or {})
    approvals.pop("script", None)
    _settings(project, approvals=approvals)


def _script_for_llm(db: Session, project: VideoProject) -> dict:
    return {**(project.script or {}), "scenes": [
        {"title": s.title, "narration": s.narration, "visual_prompt": s.visual_prompt, "duration_seconds": s.duration_seconds,
         "media_type": (s.meta or {}).get("media_type", "image"), "transition": (s.meta or {}).get("transition", "fade"),
         "character_names": []} for s in scenes_of(db, project)]}


def _run_script(db: Session, job: GenerationJob, project: VideoProject, scene_limit: int | None = None) -> None:
    brief = project.settings["brief"]
    set_stage(db, job, "script", 15, "Escrevendo o roteiro")
    n = scene_limit or _scene_count(int(project.settings["duration_seconds"]))
    r = registry.get_llm().generate_youtube_script(theme=project.settings["theme"], brief=brief, scene_count=n,
                                                   language=project.settings.get("language", "pt-BR"))
    add_log(job, "script", "Roteiro recebido", provider=r.provider, mode="mock" if r.is_mock else "live", usage=r.data.get("usage"))
    add_cost(job, r)
    script = _validate_script(r.data["script"], r.provider, scene_limit=n)
    set_stage(db, job, "scenes", 70, "Dividindo em cenas")
    _save_script(db, project, script, replace=True)
    project.status = "script_ready"


def handle_script(db: Session, job: GenerationJob) -> None:
    project = db.get(VideoProject, job.project_id)
    _run_script(db, job, project)
    job.result = {"scenes": len(scenes_of(db, project))}
    db.flush()


def handle_tool(db: Session, job: GenerationJob) -> None:
    project = db.get(VideoProject, job.project_id)
    p = job.params
    set_stage(db, job, "script", 30, "Aplicando ferramenta ao roteiro")
    r = registry.get_llm().revise_youtube_script(script=_script_for_llm(db, project), action=p["action"], instruction=p.get("instruction", ""),
                                                 brief=project.settings["brief"], language=project.settings.get("language", "pt-BR"))
    add_log(job, "script", f"Ferramenta {p['action']}", provider=r.provider, mode="mock" if r.is_mock else "live", usage=r.data.get("usage"))
    add_cost(job, r)
    script = _validate_script(r.data["script"], r.provider)
    if p["action"] == "change_language":
        lang = p.get("instruction", "").strip()
        if lang:
            _settings(project, language=lang[:10])
    _save_script(db, project, script, replace=False)
    project.status = p.get("prev_status") if p.get("prev_status") not in (None, "processing", "draft") else "script_ready"
    job.result = {"action": p["action"]}
    db.flush()


class ScriptEdit(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    summary: str = Field("", max_length=1000)
    sections: list[dict] = Field(default_factory=list, max_length=12)


def update_script_meta(project: VideoProject, body: ScriptEdit) -> None:
    secs = [{"key": str(s.get("key", ""))[:20], "text": str(s.get("text", ""))[:3000]} for s in body.sections]
    project.script = {**(project.script or {}), "title": body.title.strip(), "summary": body.summary.strip(), "sections": secs}
    project.title = body.title.strip()[:200]


def approve(project: VideoProject, step: str) -> None:
    if step not in ("script", "characters", "scenes", "narration", "thumbnail", "metadata"):
        raise UserInputError("Etapa inválida.", code="bad_step")
    if step == "script" and not project.script:
        raise UserInputError("Não há roteiro para aprovar.", code="no_script")
    _settings(project, approvals={**(project.settings.get("approvals") or {}), step: True})


# ---------- cenas ----------
class SceneIn(BaseModel):
    title: str | None = Field(None, max_length=120)
    narration: str | None = Field(None, max_length=2000)
    caption: str | None = Field(None, max_length=2000)
    visual_prompt: str | None = Field(None, max_length=1500)
    duration_seconds: float | None = Field(None, ge=1, le=60)
    media_type: str | None = None
    transition: str | None = None
    effects: list[str] | None = Field(None, max_length=6)


def _mark(sc: VideoScene, *flags: str) -> None:
    sc.dirty = sorted(set(sc.dirty or []) | set(flags))


def update_scene(db: Session, project: VideoProject, sc: VideoScene, body: SceneIn) -> None:
    _assert_idle(project)
    data = body.model_dump(exclude_unset=True)
    if "media_type" in data and data["media_type"] not in MEDIA_TYPES:
        raise UserInputError("Tipo de mídia inválido.", code="bad_media_type")
    if "transition" in data and data["transition"] not in TRANSITIONS:
        raise UserInputError("Transição inválida.", code="bad_transition")
    meta = dict(sc.meta or {})
    for k in ("media_type", "transition"):
        if data.get(k):
            meta[k] = data[k]
    if data.get("effects") is not None:
        meta["effects"] = [str(e)[:40] for e in data["effects"]]
    if data.get("visual_prompt") is not None and data["visual_prompt"] != sc.visual_prompt:
        sc.visual_prompt = data["visual_prompt"]
        if meta.get("media_type") != "upload":
            _mark(sc, "scene_image")
    if data.get("narration") is not None and data["narration"] != sc.narration:
        if sc.caption in (None, "", sc.narration):
            sc.caption = data["narration"]
        sc.narration = data["narration"]
    for k in ("title", "caption", "duration_seconds"):
        if data.get(k) is not None:
            setattr(sc, k, data[k])
    sc.meta = meta
    if has_render(db, project):
        _mark(sc, "render")


def _reindex(db: Session, project: VideoProject, ordered: list[VideoScene]) -> None:
    for i, sc in enumerate(ordered):  # dois passos: evita violar uq_scene_index durante a troca
        sc.index = 10_000 + i
    db.flush()
    for i, sc in enumerate(ordered):
        sc.index = i
    db.flush()


def reorder(db: Session, project: VideoProject, ids: list[uuid.UUID]) -> None:
    _assert_idle(project)
    scenes = scenes_of(db, project)
    by_id = {s.id: s for s in scenes}
    if set(ids) != set(by_id) or len(ids) != len(scenes):
        raise UserInputError("A nova ordem precisa conter todas as cenas.", code="bad_order")
    _reindex(db, project, [by_id[i] for i in ids])


def add_scene(db: Session, project: VideoProject, after: VideoScene | None, copy_of: VideoScene | None = None) -> VideoScene:
    _assert_idle(project)
    scenes = scenes_of(db, project)
    if len(scenes) >= MAX_SCENES:
        raise UserInputError(f"Limite de {MAX_SCENES} cenas.", code="scenes_limit")
    src = copy_of
    new = VideoScene(project_id=project.id, kind=KIND, index=20_000 + len(scenes),
                     title=(f"{src.title} (cópia)" if src else "Nova cena")[:120], narration=src.narration if src else "",
                     caption=src.caption if src else "", visual_prompt=src.visual_prompt if src else "",
                     duration_seconds=src.duration_seconds if src else 5.0, character_ids=list(src.character_ids) if src else [],
                     image_asset_id=src.image_asset_id if src else None, status="draft",
                     dirty=list(src.dirty or []) if src else ["scene_image"],
                     meta={k: v for k, v in (src.meta or {}).items() if k not in ("audio_hash",)} if src else {"media_type": "image", "transition": "fade"})
    db.add(new)
    db.flush()
    pos = (after.index + 1) if after is not None else len(scenes)
    ordered = scenes[:pos] + [new] + scenes[pos:]
    _reindex(db, project, ordered)
    return new


def delete_scene(db: Session, project: VideoProject, sc: VideoScene) -> None:
    _assert_idle(project)
    scenes = scenes_of(db, project)
    if len(scenes) <= 1:
        raise UserInputError("A produção precisa de pelo menos uma cena.", code="last_scene")
    db.delete(sc)
    db.flush()
    _reindex(db, project, [s for s in scenes if s.id != sc.id])


def _store(db: Session, user_id, project: VideoProject, path: str, key: str, ctype: str, kind: str, *, scene_id=None,
           is_mock=False, meta: dict | None = None, **extra) -> VideoAsset:
    registry.get_storage().put_file(path, key, ctype)
    a = VideoAsset(user_id=user_id, project_id=project.id, scene_id=scene_id, kind=kind, storage_key=key, content_type=ctype,
                   size_bytes=os.path.getsize(path), is_mock=is_mock, meta=meta or {}, **extra)
    db.add(a)
    db.flush()
    return a


def _read_image_upload(file: UploadFile, max_mb: int = 15):
    from PIL import Image, UnidentifiedImageError

    data = io.BytesIO()
    while chunk := file.file.read(1024 * 1024):
        data.write(chunk)
        if data.tell() > max_mb * 1024 * 1024:
            raise UserInputError(f"Imagens até {max_mb} MB.", code="file_too_large")
    raw = data.getvalue()
    if not raw:
        raise UserInputError("Arquivo vazio.", code="empty_file")
    try:
        Image.MAX_IMAGE_PIXELS = 40_000_000
        with Image.open(io.BytesIO(raw)) as probe:
            probe.verify()
        img = Image.open(io.BytesIO(raw))
        if img.format not in ("PNG", "JPEG", "WEBP"):
            raise UserInputError("Formato não suportado. Envie PNG, JPG ou WEBP.", code="bad_image")
        img.load()
        return img.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError):
        raise UserInputError("Formato não suportado. Envie PNG, JPG ou WEBP.", code="bad_image") from None


def replace_scene_media(db: Session, user: User, project: VideoProject, sc: VideoScene, file: UploadFile) -> None:
    """Material enviado pelo usuário substitui a imagem da cena (sem custo, sem IA)."""
    _assert_idle(project)
    img = _read_image_upload(file)
    img.thumbnail((2560, 2560))
    with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
        img.save(tmp.name, "PNG", optimize=True)
        path = tmp.name
    try:
        a = _store(db, user.id, project, path, f"users/{user.id}/projects/{project.id}/uploads/{uuid.uuid4().hex}.png",
                   "image/png", "image", scene_id=sc.id, width=img.width, height=img.height)
    finally:
        os.unlink(path)
    sc.image_asset_id = a.id
    sc.meta = {**(sc.meta or {}), "media_type": "upload"}
    sc.dirty = sorted((set(sc.dirty or []) - {"scene_image"}) | ({"render"} if has_render(db, project) else set()))


# ---------- áudio ----------
class AudioSettings(BaseModel):
    voice: str | None = Field(None, max_length=80)
    speech_rate: float | None = Field(None, ge=0.5, le=2.0)
    language: str | None = Field(None, pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    music_volume: int | None = Field(None, ge=0, le=100)
    music_fade_in: float | None = Field(None, ge=0, le=10)
    music_fade_out: float | None = Field(None, ge=0, le=10)
    remove_music: bool = False


def update_audio(db: Session, project: VideoProject, body: AudioSettings) -> None:
    _assert_idle(project)
    brief = dict(project.settings["brief"])
    for k in ("voice", "speech_rate", "language"):
        v = getattr(body, k)
        if v is not None:
            brief[k] = v
    music = project.settings.get("music")
    if body.remove_music:
        music = None
    elif music:
        music = {**music, **{k: v for k, v in {"volume": body.music_volume, "fade_in": body.music_fade_in,
                                               "fade_out": body.music_fade_out}.items() if v is not None}}
    _settings(project, brief=brief, music=music, language=brief.get("language", project.settings.get("language")))
    if has_render(db, project):
        for sc in scenes_of(db, project):
            _mark(sc, "render")


def upload_music(db: Session, user: User, project: VideoProject, file: UploadFile) -> VideoAsset:
    """Trilha própria/licenciada enviada pelo usuário (validada pelo conteúdo com ffprobe)."""
    _assert_idle(project)
    if not ffmpeg.available():
        raise ProviderNotConfigured("Trilha sonora indisponível: FFmpeg não configurado no servidor.")
    ext = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/mp4": ".m4a",
           "audio/x-m4a": ".m4a", "audio/aac": ".aac", "audio/ogg": ".ogg"}.get((file.content_type or "").lower())
    if not ext:
        raise UserInputError("Envie um áudio MP3, WAV, M4A, AAC ou OGG.", code="bad_audio")
    with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
        size = 0
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            if size > 30 * 1024 * 1024:
                tmp.close()
                os.unlink(tmp.name)
                raise UserInputError("Áudios até 30 MB.", code="file_too_large")
            tmp.write(chunk)
        path = tmp.name
    try:
        dur = ffmpeg.probe_audio(path)
        a = _store(db, user.id, project, path, f"users/{user.id}/projects/{project.id}/music/{uuid.uuid4().hex}{ext}",
                   file.content_type, "audio", duration_seconds=dur, meta={"role": "music", "filename": (file.filename or "")[:120]})
    finally:
        os.unlink(path)
    prev = project.settings.get("music") or {}
    _settings(project, music={"asset_id": str(a.id), "volume": prev.get("volume", 20), "fade_in": prev.get("fade_in", 2.0),
                              "fade_out": prev.get("fade_out", 3.0), "filename": a.meta.get("filename")})
    return a


def voice_preview(db: Session, user: User, project: VideoProject) -> dict:
    registry.assert_enabled(db, "tts")
    tts = registry.get_tts()
    if not tts.configured():
        raise ProviderNotConfigured("Provedor de voz (TTS) aguardando configuração")
    brief = project.settings["brief"]
    registry.assert_tts_language(brief.get("language", "pt-BR"))
    sample = "Olá! Esta é uma prévia da voz escolhida para a sua produção." if brief.get("language", "pt-BR").startswith("pt") \
        else "Hello! This is a preview of the voice selected for your production."
    # prévia gratuita: a mesma voz/idioma reaproveita o áudio já gerado (não chama o provedor de novo)
    voice_key = hashlib.sha256(f"{tts.name}|{brief.get('voice') or ''}|{brief.get('language', 'pt-BR')}|{sample}".encode()).hexdigest()[:24]
    for prev in db.scalars(select(VideoAsset).where(VideoAsset.project_id == project.id, VideoAsset.kind == "audio",
                                                    VideoAsset.is_mock.is_(tts.is_mock))):
        if (prev.meta or {}).get("role") == "preview" and prev.meta.get("voice_key") == voice_key:
            return {"available": True, "url": registry.get_storage().signed_url(prev.storage_key, get_settings().SIGNED_URL_TTL_SECONDS),
                    "message": None}
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "preview.mp3")
        r = tts.synthesize(text=sample, voice=brief.get("voice") or None, language=brief.get("language", "pt-BR"), out_path=out, duration_hint=4)
        if r.data.get("silent") or not os.path.exists(out):
            return {"available": False, "url": None, "message": "O provedor de voz atual é de demonstração e não gera áudio."}
        a = _store(db, user.id, project, out, f"users/{user.id}/projects/{project.id}/voice-preview/{uuid.uuid4().hex}.mp3",
                   "audio/mpeg", "audio", meta={"role": "preview", "voice_key": voice_key}, is_mock=r.is_mock)
    return {"available": True, "url": registry.get_storage().signed_url(a.storage_key, get_settings().SIGNED_URL_TTL_SECONDS), "message": None}


# ---------- exportação ----------
class ExportSettings(BaseModel):
    aspect: str = "16:9"
    height: int = 1080
    fps: int = 30
    quality: str = "standard"


def update_export(db: Session, project: VideoProject, body: ExportSettings) -> None:
    _assert_idle(project)
    if body.aspect not in ASPECTS or body.height not in (720, 1080) or body.fps not in (24, 25, 30, 60) or body.quality not in ("standard", "high"):
        raise UserInputError("Configuração de exportação inválida.", code="bad_export")
    if body.aspect != project.settings.get("aspect"):
        for sc in scenes_of(db, project):  # imagens geradas para outro formato precisam ser refeitas
            if (sc.meta or {}).get("media_type") != "upload":
                _mark(sc, "scene_image")
    _settings(project, export=body.model_dump(), aspect=body.aspect)
    if has_render(db, project):
        for sc in scenes_of(db, project):
            _mark(sc, "render")


# ---------- produção (imagens + narração + render) ----------
def start_produce(db: Session, user: User, project: VideoProject, key: str):
    if (prev := _existing(db, user, key)) is not None:
        return prev, False
    produce_breakdown(db, project)  # valida que há roteiro/cenas
    if project.settings.get("mode") == "assisted" and not (project.settings.get("approvals") or {}).get("script"):
        raise DomainError("Aprove o roteiro antes de produzir o vídeo.", code="approval_required")
    is_mock = _media_providers(db)
    if _pending_audio(scenes_of(db, project), project.settings["brief"]):
        registry.assert_tts_language(project.settings["brief"].get("language", "pt-BR"))
    if any((s.meta or {}).get("media_type") == "video" for s in _pending_images(scenes_of(db, project))):
        _assert_animation(db, user.id)
    cost, _ = produce_breakdown(db, project)
    return _job(db, user, project, "yt_produce", cost, {}, key, is_mock)


def start_scene_image(db: Session, user: User, project: VideoProject, sc: VideoScene, key: str):
    if (prev := _existing(db, user, key)) is not None:
        return prev, False
    if (sc.meta or {}).get("media_type") == "upload":
        raise UserInputError("Esta cena usa material enviado por você. Mude o tipo de mídia para gerar com IA.", code="upload_scene")
    registry.assert_enabled(db, "image", "storage")
    img = registry.get_image()
    if not img.configured():
        raise ProviderNotConfigured(f"{getattr(img, 'label', img.name)} aguardando configuração")
    if (sc.meta or {}).get("media_type") == "video":
        _assert_animation(db, user.id)
    return _job(db, user, project, "yt_scene_image", _scene_price(project, sc),
                {"scene_id": str(sc.id)}, key, img.is_mock)


def _visual_prompt(project: VideoProject, sc: VideoScene) -> str:
    brief = project.settings["brief"]
    parts = [sc.visual_prompt or sc.title or ""]
    if brief.get("visual_style"):
        parts.append(f"visual style: {brief['visual_style']}")
    sc_cfg = brief.get("style_config") or {}
    if sc_cfg.get("composition"):
        parts.append(f"composition: {sc_cfg['composition']}")
    if sc_cfg.get("textures"):
        parts.append("textures: " + ", ".join(sc_cfg["textures"]))
    if brief.get("palette"):
        parts.append("color palette: " + ", ".join(brief["palette"][:6]))
    chars = {c["id"]: c for c in brief.get("characters", [])}
    for cid in sc.character_ids or []:  # descrição idêntica em todas as cenas = consistência de personagem
        c = chars.get(str(cid))
        if c and (c.get("visual_traits") or c.get("description")):
            parts.append(f"{c['name']}: {c.get('visual_traits') or c.get('description')}")
    mt = (sc.meta or {}).get("media_type")
    if mt == "graphic":
        parts.append("clean infographic illustration, no text")
    elif mt == "environment":
        parts.append("wide establishing shot, no people")
    elif mt == "animated_text":
        parts.append("minimal background suitable for large animated text overlay")
    return " | ".join(p for p in parts if p)[:3000]


def _anim_key(db: Session, project: VideoProject, sc: VideoScene) -> str:
    """Conteúdo da cena animada: mesmos dados de imagem e de movimento = mesmo segmento (reaproveitado após falha)."""
    refs = sorted(str(r) for r in db.scalars(select(VideoCharacter.reference_asset_id).where(
        VideoCharacter.user_id == project.user_id, VideoCharacter.id.in_([uuid.UUID(str(c)) for c in sc.character_ids or []]))))
    return animation.content_key("yt_scene", _visual_prompt(project, sc), refs, project.settings.get("aspect", "16:9"),
                                 registry.get_image().name, get_settings().GEMINI_IMAGE_MODEL, _anim_seconds(project, sc),
                                 animation.motion_prompt(sc.visual_prompt or sc.title))


def _gen_image(db: Session, job: GenerationJob, project: VideoProject, sc: VideoScene, work: str) -> None:
    key = _anim_key(db, project, sc) if _is_video(sc) else None
    hit = animation.reuse(db, job, sc, key, work) if key else None
    if hit:  # segmento pago numa tentativa anterior que falhou: imagem de origem + animação, sem novo custo
        path, r_mock = hit[0], False
    else:
        img = registry.get_image()
        path = os.path.join(work, f"img_{sc.index}.png")
        refs = characters.reference_paths(db, job.user_id, sc.character_ids, work)
        r = img.generate_image(prompt=_visual_prompt(project, sc), aspect=project.settings.get("aspect", "16:9"), out_path=path,
                               label=sc.title or f"Cena {sc.index + 1}", references=refs)
        add_log(job, "images", f"Imagem da cena {sc.index + 1}", provider=r.provider, mode="mock" if r.is_mock else "live",
                references=len(refs))
        add_cost(job, r)
        r_mock = r.is_mock
    a = _store(db, job.user_id, project, path, f"users/{job.user_id}/projects/{project.id}/images/{sc.id}-{job.id}.png",
               "image/png", "image", scene_id=sc.id, is_mock=r_mock)
    sc.image_asset_id = a.id
    sc.output_asset_id = None
    if _is_video(sc):
        _animate(db, job, project, sc, path, work, key, hit[1] if hit else None)
    sc.dirty = sorted((set(sc.dirty or []) - {"scene_image"}) | ({"render"} if has_render(db, project) else set()))


def _animate(db: Session, job: GenerationJob, project: VideoProject, sc: VideoScene, image_path: str, work: str,
             key: str, cached: str | None = None) -> None:
    """Integração com Criar Vídeo 3D: anima a imagem da cena com o mesmo provedor e preço do módulo 3D.
    O clipe vira a mídia da cena na timeline; no render, o último quadro fica congelado até o fim da narração."""
    anim = registry.get_animation()
    out = os.path.join(work, f"anim_{sc.index}.mp4")
    secs = _anim_seconds(project, sc)
    if cached:
        shutil.copyfile(cached, out)
        is_mock = False
    else:
        r = animation.animate(db, job, sc, key=key, image_path=image_path, secs=secs,
                              aspect=project.settings.get("aspect", "16:9"), prompt=animation.motion_prompt(sc.visual_prompt or sc.title),
                              out_path=out)
        add_log(job, "animation", f"Animação 3D da cena {sc.index + 1}", provider=r.provider, mode="mock" if r.is_mock else "live")
        if anim.is_mock:
            add_cost(job, r)
        is_mock = r.is_mock
    if os.path.exists(out) and os.path.getsize(out) > 0:
        a = _store(db, job.user_id, project, out, f"users/{job.user_id}/projects/{project.id}/animations/{sc.id}-{job.id}.mp4",
                   "video/mp4", "scene_video", scene_id=sc.id, is_mock=is_mock, duration_seconds=secs,
                   meta={"role": "animation", "source": "video_3d"})
        sc.output_asset_id = a.id
    # Provedor de demonstração não gera MP4: o render aplica movimento de câmera sobre a imagem.


def _synthesize(db: Session, job: GenerationJob, project: VideoProject, sc: VideoScene, work: str) -> None:
    brief = project.settings["brief"]
    tts = registry.get_tts()
    path = os.path.join(work, f"voice_{sc.index}.mp3")
    r = tts.synthesize(text=sc.narration or "", voice=brief.get("voice") or None, language=brief.get("language", "pt-BR"),
                       out_path=path, duration_hint=sc.duration_seconds or 5)
    add_log(job, "voice", f"Narração da cena {sc.index + 1}", provider=r.provider, mode="mock" if r.is_mock else "live")
    add_cost(job, r)
    meta = {**(sc.meta or {}), "audio_hash": _audio_hash(sc, brief)}
    if r.data.get("silent") or not os.path.exists(path):
        sc.audio_asset_id, meta["audio_silent"] = None, True
    else:
        a = _store(db, job.user_id, project, path, f"users/{job.user_id}/projects/{project.id}/voice/{sc.id}-{job.id}.mp3",
                   "audio/mpeg", "audio", scene_id=sc.id, is_mock=r.is_mock, meta={"role": "narration"})
        sc.audio_asset_id, meta["audio_silent"] = a.id, False
    sc.meta = meta


def _render(db: Session, job: GenerationJob, project: VideoProject, scenes: list[VideoScene], work: str) -> VideoAsset:
    storage = registry.get_storage()
    s = project.settings
    exp = s.get("export") or {}
    brief = s["brief"]
    set_stage(db, job, "render", 80, "Montando o vídeo")
    if not ffmpeg.available():
        if get_settings().AI_PROVIDER_MODE != "mock":
            raise TechnicalError("FFmpeg indisponível para render", code="render_unavailable", stage="render")
        out = os.path.join(work, "final.json")
        Path(out).write_text(json.dumps({
            "mock": True, "note": "Prévia de demonstração: FFmpeg indisponível; nenhum vídeo real foi gerado.",
            "title": (project.script or {}).get("title"), "export": exp,
            "scenes": [{"index": sc.index, "duration": sc.duration_seconds, "caption": sc.caption,
                        "transition": (sc.meta or {}).get("transition")} for sc in scenes],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return _store(db, job.user_id, project, out, f"users/{job.user_id}/projects/{project.id}/renders/{job.id}.json",
                      "application/json", "manifest", is_mock=True)
    items = []
    rate = float(brief.get("speech_rate") or 1.0)
    for sc in scenes:
        if not sc.image_asset_id:
            raise TechnicalError(f"Cena {sc.index + 1} sem imagem", code="missing_image", stage="render")
        img_path = os.path.join(work, f"in_{sc.index}.png")
        storage.get_file(db.get(VideoAsset, sc.image_asset_id).storage_key, img_path)
        audio, dur = None, float(sc.duration_seconds or 5)
        if sc.audio_asset_id:
            audio = os.path.join(work, f"aud_{sc.index}.mp3")
            storage.get_file(db.get(VideoAsset, sc.audio_asset_id).storage_key, audio)
            dur = max(dur, ffmpeg.probe_audio(audio) / rate + 0.3)  # sincroniza a cena com a narração
        item = {"image": img_path, "duration": dur, "caption": sc.caption or sc.narration, "audio": audio,
                "transition": (sc.meta or {}).get("transition", "fade")}
        if (sc.meta or {}).get("media_type") == "video" and sc.output_asset_id:
            va = db.get(VideoAsset, sc.output_asset_id)
            if va is not None and va.kind == "scene_video":
                item["video"] = os.path.join(work, f"anim_in_{sc.index}.mp4")  # clipe 3D; último quadro congelado até o fim da narração
                storage.get_file(va.storage_key, item["video"])
        items.append(item)
    ident = brief.get("identity") or {}
    wm = None
    if ident.get("watermark_asset_id"):
        wa = db.get(VideoAsset, uuid.UUID(str(ident["watermark_asset_id"])))
        if wa is not None and wa.user_id == project.user_id:
            wm = os.path.join(work, "watermark.png")
            storage.get_file(wa.storage_key, wm)
    music = None
    m = s.get("music")
    if m and m.get("asset_id"):
        ma = db.get(VideoAsset, uuid.UUID(m["asset_id"]))
        if ma is not None and ma.user_id == project.user_id:
            mp = os.path.join(work, "music" + Path(ma.storage_key).suffix)
            storage.get_file(ma.storage_key, mp)
            music = {"path": mp, "volume": m.get("volume", 20), "fade_in": m.get("fade_in", 2), "fade_out": m.get("fade_out", 3)}
    out = os.path.join(work, "final.mp4")
    ffmpeg.render_youtube(items, out, aspect=exp.get("aspect", s.get("aspect", "16:9")), height=int(exp.get("height", 1080)),
                          fps=int(exp.get("fps", 30)), quality=exp.get("quality", "standard"), work_dir=work,
                          captions=brief.get("captions"), speech_rate=rate, watermark_image=wm,
                          watermark_position=ident.get("watermark_position", "inferior_direito"),
                          watermark_opacity=int(ident.get("watermark_opacity", 70)), music=music,
                          mock_label="DEMONSTRAÇÃO" if job.is_mock else None)
    return _store(db, job.user_id, project, out, f"users/{job.user_id}/projects/{project.id}/renders/{job.id}.mp4", "video/mp4",
                  "render", is_mock=job.is_mock, duration_seconds=sum(i["duration"] for i in items))


def _run_produce(db: Session, job: GenerationJob, project: VideoProject, work: str) -> None:
    scenes = scenes_of(db, project)
    if missing := _missing_media(scenes):  # nada é gerado antes desta checagem (reembolso integral sem entregar nada)
        raise TechnicalError(f"Cena {missing[0].index + 1} sem arquivo enviado", code="missing_upload", stage="validate")
    pend = _pending_images(scenes)
    for i, sc in enumerate(pend):
        set_stage(db, job, "images", 10 + int(40 * i / max(1, len(pend))), f"Gerando elementos visuais {i + 1}/{len(pend)}")
        _gen_image(db, job, project, sc, work)
    aud = _pending_audio(scenes, project.settings["brief"])
    for i, sc in enumerate(aud):
        set_stage(db, job, "voice", 50 + int(25 * i / max(1, len(aud))), f"Gerando narração {i + 1}/{len(aud)}")
        _synthesize(db, job, project, sc, work)
    asset = _render(db, job, project, scenes, work)
    job.output_asset_id = asset.id
    for sc in scenes:
        sc.dirty, sc.status = [], "ready"
    project.status = "completed"
    if not project.thumbnail_asset_id and scenes and scenes[0].image_asset_id:
        project.thumbnail_asset_id = scenes[0].image_asset_id


def handle_produce(db: Session, job: GenerationJob) -> None:
    project = db.get(VideoProject, job.project_id)
    work = _work_dir(job.id)
    try:
        _run_produce(db, job, project, work)
        job.result = {"scenes": len(scenes_of(db, project))}
        db.flush()
    finally:
        shutil.rmtree(work, ignore_errors=True)


def handle_scene_image(db: Session, job: GenerationJob) -> None:
    project = db.get(VideoProject, job.project_id)
    sc = db.get(VideoScene, uuid.UUID(job.params["scene_id"]))
    if sc is None or sc.project_id != project.id:
        raise UserInputError("A cena foi removida.", code="scene_missing")
    work = _work_dir(job.id)
    try:
        set_stage(db, job, "images", 30, f"Regenerando a cena {sc.index + 1}")
        _gen_image(db, job, project, sc, work)
        project.status = job.params.get("prev_status") or "script_ready"
        job.result = {"scene_id": str(sc.id)}
        db.flush()
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------- thumbnails ----------
class ThumbDesign(BaseModel):
    text: str = Field("", max_length=80)
    font_size: int = Field(110, ge=30, le=220)
    text_color: str = Field("#FFFFFF", pattern=r"^#[0-9A-Fa-f]{6}$")
    outline_color: str = Field("#000000", pattern=r"^#[0-9A-Fa-f]{6}$")
    outline: int = Field(8, ge=0, le=20)
    shadow: bool = True
    position: str = Field("inferior_esquerdo")
    uppercase: bool = True
    show_logo: bool = True
    zoom: float = Field(1.0, ge=1.0, le=2.0)
    focus_x: float = Field(0.5, ge=0, le=1)
    focus_y: float = Field(0.5, ge=0, le=1)


def _font(size: int):
    from PIL import ImageFont

    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/impact.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def compose_thumbnail(base, design: ThumbDesign, logo=None):
    """Recorte 16:9 (zoom/foco), texto com contorno e sombra, logo da identidade visual. Retorna JPEG ≤ 2 MB."""
    import textwrap

    from PIL import Image, ImageDraw, ImageFilter

    img = base.convert("RGB")
    tw, th = THUMB_W, THUMB_H
    r = tw / th
    w, h = img.size
    cw, ch = (w, w / r) if w / h < r else (h * r, h)
    cw, ch = cw / design.zoom, ch / design.zoom
    x0 = (w - cw) * design.focus_x
    y0 = (h - ch) * design.focus_y
    img = img.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((tw, th), Image.LANCZOS)
    text = design.text.upper() if design.uppercase else design.text
    if text.strip():
        font = _font(design.font_size)
        lines = textwrap.wrap(text, max(6, int(22 * 110 / design.font_size)))[:3]
        layer = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        line_h = int(design.font_size * 1.1)
        block_h = line_h * len(lines)
        widths = [d.textlength(ln, font=font) for ln in lines]
        m = 48
        top = {"superior": m, "centro": (th - block_h) // 2}.get(design.position.split("_")[0], th - block_h - m)
        for i, ln in enumerate(lines):
            if design.position.endswith("direito"):
                x = tw - widths[i] - m
            elif design.position.startswith("centro") or design.position == "centro":
                x = (tw - widths[i]) / 2
            else:
                x = m
            y = top + i * line_h
            if design.shadow:
                sh = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
                ImageDraw.Draw(sh).text((x + 8, y + 8), ln, font=font, fill=(0, 0, 0, 170))
                layer = Image.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6)), layer)
                d = ImageDraw.Draw(layer)
            d.text((x, y), ln, font=font, fill=design.text_color, stroke_width=design.outline, stroke_fill=design.outline_color)
        img = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")
    if logo is not None and design.show_logo:
        lg = logo.convert("RGBA")
        lg.thumbnail((180, 180))
        pos = (tw - lg.width - 36, 36) if not design.position.startswith("superior") or design.position.endswith("esquerdo") else (36, th - lg.height - 36)
        base_rgba = img.convert("RGBA")
        base_rgba.alpha_composite(lg, pos)
        img = base_rgba.convert("RGB")
    for q in (90, 82, 74, 66):
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=q, optimize=True)
        if buf.tell() <= THUMB_MAX_BYTES:
            return buf.getvalue()
    return buf.getvalue()


def _default_design(project: VideoProject) -> ThumbDesign:
    brief = project.settings["brief"]
    pal = brief.get("palette") or []
    title = ((project.settings.get("metadata") or {}).get("selected_title") or (project.script or {}).get("title") or project.title)
    words = title.replace("[MOCK]", "").split()
    return ThumbDesign(text=" ".join(words[:5])[:80], text_color=pal[-1] if pal else "#FFFFFF",
                       outline_color=pal[0] if pal else "#000000")


def _load_logo(db: Session, project: VideoProject, work: str):
    from PIL import Image

    aid = (project.settings["brief"].get("identity") or {}).get("logo_asset_id")
    if not aid:
        return None
    a = db.get(VideoAsset, uuid.UUID(str(aid)))
    if a is None or a.user_id != project.user_id:
        return None
    p = os.path.join(work, "logo" + Path(a.storage_key).suffix)
    registry.get_storage().get_file(a.storage_key, p)
    return Image.open(p)


def _save_thumbnail(db: Session, project: VideoProject, base_asset: VideoAsset, design: ThumbDesign, source: str, work: str,
                    is_mock: bool = False) -> VideoAsset:
    from PIL import Image

    bp = os.path.join(work, f"base_{base_asset.id}{Path(base_asset.storage_key).suffix}")
    registry.get_storage().get_file(base_asset.storage_key, bp)
    data = compose_thumbnail(Image.open(bp), design, _load_logo(db, project, work))
    out = os.path.join(work, f"thumb_{uuid.uuid4().hex}.jpg")
    Path(out).write_bytes(data)
    return _store(db, project.user_id, project, out, f"users/{project.user_id}/projects/{project.id}/thumbnails/{uuid.uuid4().hex}.jpg",
                  "image/jpeg", "thumbnail", is_mock=is_mock or base_asset.is_mock, width=THUMB_W, height=THUMB_H,
                  meta={"source": source, "base_asset_id": str(base_asset.id), "design": design.model_dump()})


def start_thumbnails(db: Session, user: User, project: VideoProject, count: int, prompt: str, key: str):
    if (prev := _existing(db, user, key)) is not None:
        return prev, False
    if not 1 <= count <= 4:
        raise UserInputError("Gere de 1 a 4 variações por vez.", code="bad_count")
    registry.assert_enabled(db, "image", "storage")
    img = registry.get_image()
    if not img.configured():
        raise ProviderNotConfigured(f"{getattr(img, 'label', img.name)} aguardando configuração")
    return _job(db, user, project, "yt_thumbnail", pricing.value("PRICE_YT_THUMBNAIL") * count,
                {"count": count, "prompt": prompt.strip()[:500]}, key, img.is_mock)


def _thumb_prompt(project: VideoProject, extra: str, variant: int) -> str:
    brief = project.settings["brief"]
    angles = ["close-up dramatic", "wide cinematic", "high contrast minimal", "bold colorful"]
    parts = [f"YouTube thumbnail background about: {project.settings.get('theme')}", angles[variant % 4],
             f"thumbnail style: {brief.get('thumbnail_style', '')}", f"visual style: {brief.get('visual_style', '')}",
             "no text, no letters, no logos, space for a headline"]
    if brief.get("palette"):
        parts.append("palette: " + ", ".join(brief["palette"][:5]))
    if extra:
        parts.append(extra)
    return " | ".join(p for p in parts if p)


def _run_thumbnails(db: Session, job: GenerationJob, project: VideoProject, count: int, extra: str, work: str) -> list[VideoAsset]:
    img = registry.get_image()
    design = _default_design(project)
    out = []
    for i in range(count):
        set_stage(db, job, "thumbnail", 10 + int(80 * i / count), f"Gerando thumbnail {i + 1}/{count}")
        p = os.path.join(work, f"thumbbase_{i}.png")
        r = img.generate_image(prompt=_thumb_prompt(project, extra, i), aspect="16:9", out_path=p, label=f"Thumbnail {i + 1}")
        add_log(job, "thumbnail", f"Variação {i + 1}", provider=r.provider, mode="mock" if r.is_mock else "live")
        add_cost(job, r)
        base = _store(db, project.user_id, project, p, f"users/{project.user_id}/projects/{project.id}/thumbnails/base-{uuid.uuid4().hex}.png",
                      "image/png", "image", is_mock=r.is_mock, meta={"role": "thumbnail_base"})
        out.append(_save_thumbnail(db, project, base, design, "ai", work, is_mock=r.is_mock))
    if not project.settings.get("thumbnail_asset_id") and out:
        _settings(project, thumbnail_asset_id=str(out[0].id))
    return out


def handle_thumbnail(db: Session, job: GenerationJob) -> None:
    project = db.get(VideoProject, job.project_id)
    work = _work_dir(job.id)
    try:
        thumbs = _run_thumbnails(db, job, project, int(job.params["count"]), job.params.get("prompt", ""), work)
        project.status = job.params.get("prev_status") or "script_ready"
        job.result = {"thumbnail_ids": [str(t.id) for t in thumbs]}
        db.flush()
    finally:
        shutil.rmtree(work, ignore_errors=True)


def thumbnail_from_frame(db: Session, project: VideoProject, sc: VideoScene) -> VideoAsset:
    if not sc.image_asset_id:
        raise UserInputError("Esta cena ainda não tem imagem.", code="no_image")
    work = tempfile.mkdtemp()
    try:
        return _save_thumbnail(db, project, db.get(VideoAsset, sc.image_asset_id), _default_design(project), "frame", work)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def thumbnail_from_upload(db: Session, user: User, project: VideoProject, file: UploadFile) -> VideoAsset:
    img = _read_image_upload(file, max_mb=10)
    work = tempfile.mkdtemp()
    try:
        p = os.path.join(work, "upload.png")
        img.save(p, "PNG")
        base = _store(db, user.id, project, p, f"users/{user.id}/projects/{project.id}/thumbnails/base-{uuid.uuid4().hex}.png",
                      "image/png", "image", meta={"role": "thumbnail_base"}, width=img.width, height=img.height)
        return _save_thumbnail(db, project, base, _default_design(project), "upload", work)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def edit_thumbnail(db: Session, project: VideoProject, thumb: VideoAsset, design: ThumbDesign) -> VideoAsset:
    """Editor: recompõe a partir da imagem base original (sem perda acumulada); gera nova versão."""
    base = db.get(VideoAsset, uuid.UUID(thumb.meta["base_asset_id"]))
    if base is None:
        raise NotFound("Imagem base não encontrada")
    work = tempfile.mkdtemp()
    try:
        new = _save_thumbnail(db, project, base, design, thumb.meta.get("source", "edit"), work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if project.settings.get("thumbnail_asset_id") == str(thumb.id):
        _settings(project, thumbnail_asset_id=str(new.id))
    thumb.meta = {**thumb.meta, "replaced_by": str(new.id)}
    return new


def get_thumbnail(db: Session, project: VideoProject, asset_id: uuid.UUID) -> VideoAsset:
    a = db.get(VideoAsset, asset_id)
    if a is None or a.project_id != project.id or a.kind != "thumbnail":
        raise NotFound("Thumbnail não encontrada")
    return a


# ---------- metadados e SEO ----------
def start_metadata(db: Session, user: User, project: VideoProject, key: str):
    if (prev := _existing(db, user, key)) is not None:
        return prev, False
    if not scenes_of(db, project):
        raise UserInputError("Gere o roteiro antes dos metadados.", code="no_script")
    llm = _llm(db)
    return _job(db, user, project, "yt_metadata", pricing.value("PRICE_YT_METADATA"), {}, key, llm.is_mock)


def _ts(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


def chapters(db: Session, project: VideoProject) -> list[dict]:
    """Capítulos com tempos reais das cenas (o YouTube exige o primeiro em 0:00 e mínimo de 3)."""
    t, out = 0.0, []
    for sc in scenes_of(db, project):
        out.append({"time": _ts(t), "title": (sc.title or f"Cena {sc.index + 1}").replace("[MOCK]", "").strip()[:80]})
        t += float(sc.duration_seconds or 0)
    return out if len(out) >= 3 else []


def build_description(meta: dict, chaps: list[dict]) -> str:
    parts = [meta.get("description_intro", ""), meta.get("description_summary", "")]
    if meta.get("key_points"):
        parts.append("\n".join(f"• {p}" for p in meta["key_points"]))
    if chaps:
        parts.append("Capítulos:\n" + "\n".join(f"{c['time']} {c['title']}" for c in chaps))
    if meta.get("cta"):
        parts.append(meta["cta"])
    if meta.get("links"):
        parts.append("\n".join(meta["links"]))
    if meta.get("hashtags"):
        parts.append(" ".join(meta["hashtags"]))
    return "\n\n".join(p for p in parts if p and p.strip())[:5000]


def _clean_tags(tags: list[str]) -> list[str]:
    out, total = [], 0
    for t in tags:
        t = str(t).replace("<", "").replace(">", "").strip()[:100]
        if t and t.lower() not in {o.lower() for o in out} and total + len(t) <= 480:  # limite de 500 caracteres do YouTube
            out.append(t)
            total += len(t) + 1
    return out


def handle_metadata(db: Session, job: GenerationJob) -> None:
    project = db.get(VideoProject, job.project_id)
    set_stage(db, job, "metadata", 30, "Gerando títulos e descrição")
    r = registry.get_llm().generate_youtube_metadata(script=_script_for_llm(db, project), brief=project.settings["brief"],
                                                     language=project.settings.get("language", "pt-BR"))
    add_log(job, "metadata", "Metadados recebidos", provider=r.provider, mode="mock" if r.is_mock else "live", usage=r.data.get("usage"))
    add_cost(job, r)
    m = r.data["metadata"]
    titles = [str(t).strip()[:100] for t in m.get("titles", []) if str(t).strip()][:8]
    if not titles:
        raise ProviderError("A IA não retornou títulos", provider=r.provider, stage="validate")
    hashtags = [("#" + str(h).lstrip("#").replace(" ", ""))[:40] for h in m.get("hashtags", []) if str(h).strip()][:5]
    prev = project.settings.get("metadata") or {}
    meta = {"titles": titles, "selected_title": titles[0], "description_intro": str(m.get("description_intro", ""))[:1500],
            "description_summary": str(m.get("description_summary", ""))[:2000],
            "key_points": [str(k)[:200] for k in m.get("key_points", [])][:10], "cta": str(m.get("cta", ""))[:500],
            "hashtags": hashtags, "tags": _clean_tags(m.get("tags", [])), "links": prev.get("links", []), "is_mock": r.is_mock}
    meta["description"] = build_description(meta, chapters(db, project))
    _settings(project, metadata=meta)
    project.status = job.params.get("prev_status") or "script_ready"
    job.result = {"titles": len(titles)}
    db.flush()


class MetadataEdit(BaseModel):
    selected_title: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = Field(None, max_length=5000)
    tags: list[str] | None = Field(None, max_length=40)
    hashtags: list[str] | None = Field(None, max_length=15)
    links: list[str] | None = Field(None, max_length=10)
    rebuild_description: bool = False


def update_metadata(db: Session, project: VideoProject, body: MetadataEdit) -> dict:
    meta = dict(project.settings.get("metadata") or {"titles": [], "tags": [], "hashtags": [], "links": []})
    if body.selected_title is not None:
        meta["selected_title"] = body.selected_title.strip()
        if meta["selected_title"] not in meta.get("titles", []):
            meta["titles"] = [meta["selected_title"], *meta.get("titles", [])][:10]
    if body.tags is not None:
        meta["tags"] = _clean_tags(body.tags)
    if body.hashtags is not None:
        meta["hashtags"] = [("#" + h.lstrip("#").replace(" ", ""))[:40] for h in body.hashtags if h.strip()][:15]
    if body.links is not None:
        for link in body.links:
            if not link.startswith(("https://", "http://")):
                raise UserInputError("Links devem começar com http:// ou https://", code="bad_link")
        meta["links"] = [lk.strip()[:300] for lk in body.links]
    if body.description is not None:
        meta["description"] = body.description
    elif body.rebuild_description or body.links is not None or body.hashtags is not None:
        meta["description"] = build_description(meta, chapters(db, project))
    _settings(project, metadata=meta)
    return meta


def seo_score(project: VideoProject) -> dict | None:
    """Indicador estimado e explicável (não é previsão de alcance)."""
    meta = project.settings.get("metadata")
    if not meta:
        return None
    import re

    theme = (project.settings.get("theme") or "").lower()
    words = [w for w in re.findall(r"\w{4,}", theme)]
    title = (meta.get("selected_title") or "").lower()
    desc = (meta.get("description") or "").lower()
    tags = [t.lower() for t in meta.get("tags", [])]
    factors, recs = [], []

    def add(key, label, pts, mx, rec=None):
        factors.append({"key": key, "label": label, "points": pts, "max": mx})
        if rec and pts < mx:
            recs.append(rec)

    hit = sum(1 for w in words if w in title)
    add("title_theme", "Correspondência do título com o tema", round(25 * hit / max(1, len(words))), 25,
        "Inclua a palavra-chave principal do tema no título.")
    tl = len(meta.get("selected_title") or "")
    add("title_length", "Clareza e tamanho do título", 15 if 30 <= tl <= 70 else 8 if 15 <= tl <= 100 else 0, 15,
        "Títulos entre 30 e 70 caracteres costumam ser lidos por inteiro.")
    dh = sum(1 for w in words if w in desc[:300])
    add("desc_keywords", "Palavras-chave no início da descrição", round(15 * dh / max(1, len(words))), 15,
        "Mencione o tema nas primeiras linhas da descrição.")
    dl = len(desc)
    add("desc_quality", "Qualidade da descrição", 15 if dl >= 300 else 8 if dl >= 120 else 0, 15,
        "Escreva uma descrição com pelo menos 300 caracteres.")
    add("chapters", "Organização (capítulos)", 10 if "0:00" in desc else 0, 10, "Adicione capítulos começando em 0:00.")
    th = sum(1 for w in words if any(w in t for t in tags))
    add("tags", "Tags relacionadas", min(10, len(tags)) if th else min(5, len(tags)), 10, "Adicione tags com o tema e variações.")
    add("hashtags", "Hashtags", 5 if 1 <= len(meta.get("hashtags", [])) <= 5 else 0, 5, "Use de 1 a 5 hashtags relevantes.")
    add("cta", "Chamada para ação", 5 if meta.get("cta") else 0, 5, "Inclua uma chamada para ação.")
    score = sum(f["points"] for f in factors)
    return {"score": score, "factors": factors, "recommendations": recs,
            "disclaimer": "Indicador estimado com base em boas práticas; não garante posicionamento nem alcance."}


# ---------- modo automático ----------
def start_auto(db: Session, user: User, project: VideoProject, key: str, extra_params: dict | None = None):
    if (prev := _existing(db, user, key)) is not None:
        return prev, False
    if project.settings.get("mode") != "automatic":
        raise UserInputError("Esta produção não está no modo automático.", code="bad_mode")
    if project.script:
        raise DomainError("O modo automático já foi executado. Continue pelas etapas.", code="auto_done")
    llm = _llm(db)
    is_mock = _media_providers(db) or llm.is_mock
    registry.assert_tts_language(project.settings["brief"].get("language", "pt-BR"))
    cost, _ = estimate(project)
    params = {"scene_limit": _scene_count(int(project.settings["duration_seconds"])), **(extra_params or {})}
    return _job(db, user, project, "yt_auto", cost, params, key, is_mock)


def handle_auto(db: Session, job: GenerationJob) -> None:
    project = db.get(VideoProject, job.project_id)
    work = _work_dir(job.id)
    try:
        _run_script(db, job, project, scene_limit=int(job.params["scene_limit"]))
        db.flush()
        # o custo foi confirmado para cenas de imagem: o automático não usa mídias mais caras
        for sc in scenes_of(db, project):
            if (sc.meta or {}).get("media_type") == "video":
                sc.meta = {**sc.meta, "media_type": "image"}
        _run_produce(db, job, project, work)
        db.flush()
        _run_thumbnails(db, job, project, 1, "", work)
        set_stage(db, job, "metadata", 95, "Preparando títulos e descrição")
        r = registry.get_llm().generate_youtube_metadata(script=_script_for_llm(db, project), brief=project.settings["brief"],
                                                         language=project.settings.get("language", "pt-BR"))
        add_cost(job, r)
        m = r.data["metadata"]
        titles = [str(t).strip()[:100] for t in m.get("titles", []) if str(t).strip()][:8] or [project.title]
        meta = {"titles": titles, "selected_title": titles[0], "description_intro": str(m.get("description_intro", ""))[:1500],
                "description_summary": str(m.get("description_summary", ""))[:2000],
                "key_points": [str(k)[:200] for k in m.get("key_points", [])][:10], "cta": str(m.get("cta", ""))[:500],
                "hashtags": [("#" + str(h).lstrip("#").replace(" ", ""))[:40] for h in m.get("hashtags", [])][:5],
                "tags": _clean_tags(m.get("tags", [])), "links": [], "is_mock": r.is_mock}
        meta["description"] = build_description(meta, chapters(db, project))
        _settings(project, metadata=meta)
        project.status = "completed"
        job.result = {"scenes": len(scenes_of(db, project))}
        db.flush()
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------- serialização ----------
def _url(db: Session, asset_id) -> str | None:
    if not asset_id:
        return None
    a = db.get(VideoAsset, uuid.UUID(str(asset_id)))
    return registry.get_storage().signed_url(a.storage_key, get_settings().SIGNED_URL_TTL_SECONDS) if a else None


def serialize_summary(db: Session, p: VideoProject) -> dict:
    s = p.settings or {}
    return {"id": str(p.id), "title": p.title, "status": p.status, "mode": s.get("mode"), "theme": s.get("theme"),
            "channel_id": s.get("channel_id"), "duration_seconds": s.get("duration_seconds"), "aspect": s.get("aspect"),
            "thumbnail_url": _url(db, s.get("thumbnail_asset_id") or p.thumbnail_asset_id),
            "created_at": p.created_at.isoformat() if p.created_at else None,
            "updated_at": p.updated_at.isoformat() if p.updated_at else None}


def serialize(db: Session, p: VideoProject) -> dict:
    s = p.settings or {}
    scenes = scenes_of(db, p)
    render = db.scalar(select(VideoAsset).where(VideoAsset.project_id == p.id, VideoAsset.kind.in_(("render", "manifest")))
                       .order_by(VideoAsset.created_at.desc()).limit(1))
    thumbs = list(db.scalars(select(VideoAsset).where(VideoAsset.project_id == p.id, VideoAsset.kind == "thumbnail")
                             .order_by(VideoAsset.created_at.desc())))
    thumbs = [t for t in thumbs if not (t.meta or {}).get("replaced_by")]
    brief = s.get("brief") or {}
    running = db.scalar(select(GenerationJob).where(GenerationJob.project_id == p.id, GenerationJob.status.in_(("queued", "running")))
                        .order_by(GenerationJob.created_at.desc()).limit(1))
    music = s.get("music")
    return {
        **serialize_summary(db, p),
        "settings": {k: s.get(k) for k in ("template_id", "idea_id", "language", "approvals", "export")},
        "brief": {k: brief.get(k) for k in ("niche", "audience", "tone", "narrative_style", "visual_style", "voice", "speech_rate",
                                             "language", "editing_style", "editing_style_label", "palette", "captions", "cta",
                                             "extra", "characters", "script_structure")},
        "script": p.script,
        "scenes": [{"id": str(sc.id), "index": sc.index, "title": sc.title, "narration": sc.narration, "caption": sc.caption,
                    "visual_prompt": sc.visual_prompt, "duration_seconds": sc.duration_seconds, "status": sc.status,
                    "dirty": sc.dirty or [], "media_type": (sc.meta or {}).get("media_type", "image"),
                    "transition": (sc.meta or {}).get("transition", "fade"), "effects": (sc.meta or {}).get("effects", []),
                    "has_audio": bool(sc.audio_asset_id), "image_url": _url(db, sc.image_asset_id),
                    "video_url": _url(db, sc.output_asset_id) if (sc.meta or {}).get("media_type") == "video" else None} for sc in scenes],
        "render": {"id": str(render.id), "kind": render.kind, "url": _url(db, render.id), "is_mock": render.is_mock,
                   "duration_seconds": render.duration_seconds} if render else None,
        "needs_render": bool(scenes) and (render is None or any(sc.dirty for sc in scenes)),
        "music": {**music, "url": _url(db, music.get("asset_id"))} if music else None,
        "thumbnails": [{"id": str(t.id), "url": _url(db, t.id), "source": (t.meta or {}).get("source"), "design": (t.meta or {}).get("design"),
                        "is_mock": t.is_mock, "selected": s.get("thumbnail_asset_id") == str(t.id)} for t in thumbs],
        "metadata": s.get("metadata"), "seo": seo_score(p), "chapters": chapters(db, p) if scenes else [],
        "running_job": {"id": str(running.id), "type": running.type, "progress": running.progress, "stage": running.stage} if running else None,
        "integrations": _integrations(db, p, render),
        "last_failure": _last_failure(db, p) if not running else None,
    }


def _last_failure(db: Session, p: VideoProject) -> dict | None:
    """Falha mais recente ainda não superada por uma execução bem-sucedida do mesmo tipo (para explicar e oferecer recuperação)."""
    last = db.scalar(select(GenerationJob).where(GenerationJob.project_id == p.id, GenerationJob.status.in_(("succeeded", "failed")))
                     .order_by(GenerationJob.created_at.desc()).limit(1))
    if last is None or last.status != "failed":
        return None
    return {"job_id": str(last.id), "type": last.type, "message": last.error_message or "Falha ao processar.",
            "code": last.error_code, "refund_status": last.refund_status, "at": last.created_at.isoformat()}


def _integrations(db: Session, p: VideoProject, render: VideoAsset | None) -> dict:
    """Vínculos com Criar Clipes e Comunidade (ações independentes da publicação no YouTube)."""
    from app.models import CommunityPost

    clips_id = (p.settings or {}).get("clips_project_id")
    if clips_id:
        cp = db.get(VideoProject, uuid.UUID(clips_id))
        clips_id = clips_id if cp and cp.user_id == p.user_id and not cp.deleted_at else None
    post = None
    if render is not None and render.kind == "render":
        post = db.scalar(select(CommunityPost.id).where(CommunityPost.asset_id == render.id))
    return {"clips_project_id": clips_id, "community_post_id": str(post) if post else None,
            "publishable": render is not None and render.kind == "render" and render.content_type.startswith("video/")}
