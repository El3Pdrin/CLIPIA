"""AI Stories: prompt → roteiro (LLM, JSON validado por Pydantic) → revisão →
personagens → imagem/animação/TTS → render FFmpeg → entrega."""
import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, DomainError, NotFound, ProviderError, ProviderNotConfigured, TechnicalError, UserInputError
from app.media import ffmpeg
from app.models import GenerationJob, User, VideoAsset, VideoCharacter, VideoEdit, VideoProject, VideoScene
from app.providers import registry
from app.schemas import StoryScript
from app.services import characters, cost_engine, pricing
from app.services.jobs import add_cost, add_log, assert_project_idle, create_job, set_stage


def _work_dir(job_id) -> str:
    d = Path(get_settings().WORK_DIR) / str(job_id)
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


def _characters(db: Session, user: User, ids: list) -> list[VideoCharacter]:
    if not ids:
        return []
    ids = [uuid.UUID(str(i)) for i in ids]
    chars = list(db.scalars(select(VideoCharacter).where(VideoCharacter.user_id == user.id, VideoCharacter.id.in_(ids))))
    if len(chars) != len(set(ids)):
        raise NotFound("Personagem não encontrado")
    return chars


def story_scenes(db: Session, project: VideoProject) -> list[VideoScene]:
    return list(db.scalars(select(VideoScene).where(VideoScene.project_id == project.id, VideoScene.kind == "story_scene")
                           .order_by(VideoScene.index)))


def has_render(db: Session, project: VideoProject) -> bool:
    return db.scalar(select(VideoAsset.id).where(VideoAsset.project_id == project.id, VideoAsset.kind.in_(("render", "manifest")))
                     .limit(1)) is not None


# ---------- Limites do roteiro (o preço é definido pela duração comprada) ----------
DURATION_TOLERANCE = 1.25        # folga sobre a duração comprada (roteiros do LLM variam um pouco)
DURATION_SLACK_SECONDS = 5
NARRATION_CHARS_PER_SECOND = 21  # ~1,5x o ritmo médio de fala; acima disso a narração excede o vídeo


def _max_seconds(project: VideoProject) -> float:
    d = (project.settings or {}).get("duration_seconds")
    if not d:
        raise UserInputError("Gere ou defina o roteiro antes")
    return float(d) * DURATION_TOLERANCE + DURATION_SLACK_SECONDS


def check_script_limits(project: VideoProject, durations: list[float], narrations: list[str]) -> None:
    """Duração total e tamanho da narração não podem passar do que foi orçado/cobrado."""
    limit = _max_seconds(project)
    total = sum(float(d or 0) for d in durations)
    if total > limit:
        raise UserInputError(f"Duração total das cenas ({round(total)}s) acima do limite desta história "
                             f"({int(limit)}s). Reduza as cenas ou crie um projeto com duração maior.", code="script_too_long")
    chars = sum(len((n or "").strip()) for n in narrations)
    if chars > int(limit * NARRATION_CHARS_PER_SECOND):
        raise UserInputError(f"Narração longa demais para a duração desta história (máx. {int(limit * NARRATION_CHARS_PER_SECOND)} "
                             "caracteres no total).", code="narration_too_long")


def _check_scenes(project: VideoProject, scenes: list[VideoScene]) -> None:
    check_script_limits(project, [s.duration_seconds for s in scenes], [s.narration for s in scenes])


def _assert_idle(db: Session, project: VideoProject) -> None:
    """Roteiro e cenas não mudam enquanto um job pago do projeto está na fila ou em execução."""
    busy = db.scalar(select(GenerationJob.id).where(GenerationJob.project_id == project.id,
                                                    GenerationJob.status.in_(("queued", "running"))).limit(1))
    if busy is not None:
        raise Conflict("Aguarde o processamento atual terminar para alterar o roteiro.")


# ---------- Roteiro ----------
def start_script(db: Session, user: User, project: VideoProject, data: dict, idem_key: str):
    s = get_settings()
    if project.script_generations >= pricing.value("FREE_SCRIPT_GENERATIONS_PER_PROJECT"):
        raise DomainError(f"Limite de {pricing.value('FREE_SCRIPT_GENERATIONS_PER_PROJECT')} gerações de roteiro por projeto atingido. "
                          "Edite o roteiro manualmente ou crie um novo projeto.", code="script_limit")
    registry.assert_enabled(db, "llm")
    llm = registry.get_llm()
    if not llm.configured():
        raise ProviderNotConfigured("Roteiro (Claude) aguardando configuração")
    _characters(db, user, data.get("character_ids", []))
    params = {**data, "character_ids": [str(c) for c in data.get("character_ids", [])]}
    job, created = create_job(db, user=user, project=project, type_="story_script", cost=0, params=params,
                              idem_key=idem_key, is_mock=llm.is_mock)
    if created:
        project.script_generations += 1
        project.settings = {**(project.settings or {}), **{k: params[k] for k in
                            ("duration_seconds", "style", "aspect", "language", "voice", "character_ids", "prompt")}}
        db.commit()
    return job, created


def _save_script(db: Session, project: VideoProject, script: StoryScript, chars: list[VideoCharacter], mark_dirty: bool) -> None:
    by_name = {c.name.lower(): str(c.id) for c in chars}
    old = {sc.index: sc for sc in story_scenes(db, project)}
    keep_ids = set()
    for i, s in enumerate(script.scenes):
        sc = old.get(i)
        cids = [by_name[n.lower()] for n in s.character_names if n.lower() in by_name]
        if sc:
            dirty = set(sc.dirty or [])
            if mark_dirty:
                if sc.visual_prompt != s.visual_prompt:
                    dirty.add("scene_image")
                if sc.narration != s.narration:
                    dirty.add("text")
            sc.title, sc.narration, sc.visual_prompt = s.title, s.narration, s.visual_prompt
            sc.caption = s.narration if sc.caption in (None, "", sc.narration) else sc.caption
            sc.duration_seconds, sc.character_ids, sc.dirty = s.duration_seconds, cids, sorted(dirty)
            keep_ids.add(sc.id)
        else:
            sc = VideoScene(project_id=project.id, kind="story_scene", index=i, title=s.title, narration=s.narration,
                            visual_prompt=s.visual_prompt, caption=s.narration, duration_seconds=s.duration_seconds,
                            character_ids=cids, status="draft", dirty=["scene_image"] if mark_dirty else [])
            db.add(sc)
    for idx, sc in old.items():
        if idx >= len(script.scenes):
            db.delete(sc)
    project.script = {"title": script.title, "logline": script.logline,
                      "scenes": [s.model_dump() for s in script.scenes]}
    project.title = script.title[:200] if project.title.startswith("Nova história") else project.title


def handle_script(db: Session, job: GenerationJob) -> None:
    project = db.get(VideoProject, job.project_id)
    user = db.get(User, job.user_id)
    p = job.params
    chars = _characters(db, user, p.get("character_ids", []))
    set_stage(db, job, "script", 20, "Gerando roteiro")
    r = registry.get_llm().generate_story_script(
        prompt=p["prompt"], duration_seconds=p["duration_seconds"], style=p.get("style", "cinematográfico"),
        language=p.get("language", "pt-BR"),
        characters=[{"name": c.name, "description": c.description, "visual_traits": c.visual_traits} for c in chars],
    )
    add_log(job, "script", "Roteiro recebido", provider=r.provider, mode="mock" if r.is_mock else "live", usage=r.data.get("usage"))
    add_cost(job, r)
    raw = r.data["script"]
    for i, sc in enumerate(raw.get("scenes", [])):
        sc["index"] = i
    try:
        script = StoryScript.model_validate(raw)
    except ValidationError as e:
        raise ProviderError(f"Roteiro retornado pelo LLM é inválido: {e.error_count()} erro(s)", provider=r.provider, stage="validate") from e
    set_stage(db, job, "validate", 80, "Roteiro validado")
    db.execute(delete(VideoScene).where(VideoScene.project_id == project.id, VideoScene.kind == "story_scene"))
    db.flush()
    _save_script(db, project, script, chars, mark_dirty=False)
    project.status = "script_ready"
    job.result = {"scenes": len(script.scenes)}
    db.flush()


def update_script(db: Session, user: User, project: VideoProject, script: StoryScript) -> None:
    _assert_idle(db, project)
    check_script_limits(project, [s.duration_seconds for s in script.scenes], [s.narration for s in script.scenes])
    chars = _characters(db, user, (project.settings or {}).get("character_ids", []))
    for i, sc in enumerate(script.scenes):
        sc.index = i
    _save_script(db, project, script, chars, mark_dirty=has_render(db, project))
    if project.status in ("draft", "failed"):
        project.status = "script_ready"
    db.add(VideoEdit(project_id=project.id, user_id=user.id, edit_type="script", payload={"scenes": len(script.scenes)}, cost_credits=0))
    db.commit()


# ---------- Geração ----------
def _ensure_generation_providers(project: VideoProject) -> bool:
    img, anim, tts = registry.get_image(), registry.get_animation(), registry.get_tts()
    for p in (img, anim, tts):
        if not p.configured():
            raise ProviderNotConfigured(f"{getattr(p, 'label', p.name)} aguardando configuração")
    registry.assert_tts_language((project.settings or {}).get("language", "pt-BR"))
    if not ffmpeg.available() and get_settings().AI_PROVIDER_MODE != "mock":
        raise ProviderNotConfigured("Render (FFmpeg) aguardando configuração no servidor")
    return img.is_mock or anim.is_mock or tts.is_mock


def estimate(project: VideoProject, scenes: int | None = None) -> dict:
    """Orçamento da geração completa: custo real configurado + margem (modo variável) ou tabela vigente."""
    d = (project.settings or {}).get("duration_seconds")
    if not d:
        raise UserInputError("Gere ou defina o roteiro antes")
    return cost_engine.story_estimate(duration_seconds=int(d), scenes=scenes or 1)


def full_cost(project: VideoProject, scenes: int | None = None) -> int:
    return estimate(project, scenes)["credits"]


def quote(db: Session, project: VideoProject) -> tuple[int, list[dict]]:
    sc = story_scenes(db, project)
    if not sc:
        raise UserInputError("O projeto ainda não tem roteiro")
    est = estimate(project, len(sc))
    label = f"História de {project.settings.get('duration_seconds')}s, {len(sc)} cena(s) (geração completa)"
    if est["mode"] == "variable":
        label += " — orçamento máximo; se o custo real for menor, a diferença é devolvida"
    return est["credits"], [{"item": label, "credits": est["credits"]}]


def start_generate(db: Session, user: User, project: VideoProject, idem_key: str):
    scenes = story_scenes(db, project)
    if not scenes:
        raise UserInputError("O projeto ainda não tem roteiro")
    _check_scenes(project, scenes)
    assert_project_idle(db, user, project, idem_key)
    registry.assert_enabled(db, "image", "animation", "tts", "storage")
    is_mock = _ensure_generation_providers(project)
    est = estimate(project, len(story_scenes(db, project)))
    cost = est["credits"]
    return create_job(db, user=user, project=project, type_="story_generate", cost=cost,
                      params={"full": True, "cost_mode": est["mode"]},
                      idem_key=idem_key, is_mock=is_mock)


def plan_edit(db: Session, project: VideoProject, edit_type: str, scene_id) -> tuple[int, list[str], str]:
    p = pricing.edit_prices()
    if edit_type == "full":
        n = len(story_scenes(db, project))
        if not n:
            raise UserInputError("O projeto ainda não tem roteiro")
        return full_cost(project, n), ["images", "voice", "animation", "render"], "Nova geração completa: custo integral"
    if not has_render(db, project):
        raise UserInputError("Gere a história antes de editar o vídeo")
    if edit_type == "scene_image":
        if not scene_id:
            raise UserInputError("Informe a cena")
        return p["scene_image"], ["image:1", "render"], "Troca de imagem de 1 cena + novo render"
    return p[edit_type], ["render"], "Edição textual/legenda/música: apenas novo render"


def start_edit(db: Session, user: User, project: VideoProject, edit_type: str, scene_id, payload: dict, idem_key: str):
    assert_project_idle(db, user, project, idem_key)  # antes de aplicar a edição nas cenas
    cost, reprocess, _ = plan_edit(db, project, edit_type, scene_id)
    registry.assert_enabled(db, "image", "animation", "tts", "storage")
    is_mock = _ensure_generation_providers(project)
    scene = None
    if scene_id:
        scene = db.get(VideoScene, scene_id)
        if not scene or scene.project_id != project.id:
            raise NotFound("Cena não encontrada")
    if edit_type != "full":
        missing = [s for s in story_scenes(db, project) if not s.image_asset_id and s.id != scene_id]
        if missing:
            raise UserInputError(f"A cena {missing[0].index + 1} não tem imagem: regenere essa cena ou faça uma geração completa")
    # Aplicação da edição (gratuita) antes do reprocessamento
    if edit_type == "text" and scene:
        scene.narration = str(payload.get("narration", scene.narration))[:1200]
    if edit_type == "caption" and scene:
        scene.caption = str(payload.get("caption", scene.caption))[:5000]
    if edit_type == "music":
        project.settings = {**project.settings, "music": str(payload.get("music") or "")[:60] or None}
    if edit_type == "scene_image" and scene and payload.get("visual_prompt"):
        scene.visual_prompt = str(payload["visual_prompt"])[:1500]
    scenes = story_scenes(db, project)
    _check_scenes(project, scenes)  # inclui a narração editada acima
    jt = "story_generate" if edit_type == "full" else "story_edit"
    params = {"edit_type": edit_type, "scene_id": str(scene_id) if scene_id else None, "full": edit_type == "full"}
    if edit_type == "full":
        params["cost_mode"] = estimate(project, len(scenes))["mode"]  # mesmo acerto final da geração inicial
    job, created = create_job(db, user=user, project=project, type_=jt, cost=cost, params=params,
                              idem_key=idem_key, is_mock=is_mock)
    if created:
        db.add(VideoEdit(project_id=project.id, user_id=user.id, scene_id=scene_id, edit_type=edit_type, payload=payload,
                         cost_credits=cost, job_id=job.id))
    db.commit()
    return job, created


def _gen_image(db, job, project, sc, work) -> None:
    img = registry.get_image()
    path = os.path.join(work, f"img_{sc.index}.png")
    chars = []
    if sc.character_ids:
        chars = list(db.scalars(select(VideoCharacter).where(VideoCharacter.user_id == job.user_id,
                                                             VideoCharacter.id.in_([uuid.UUID(c) for c in sc.character_ids]))))
    prompt = sc.visual_prompt + "".join(f" | {c.name}: {c.visual_traits}" for c in chars if c.visual_traits)
    refs = characters.reference_paths(db, job.user_id, sc.character_ids, work)
    r = img.generate_image(prompt=prompt, aspect=project.settings.get("aspect", "9:16"), out_path=path,
                           label=sc.title or f"Cena {sc.index + 1}", references=refs)
    add_log(job, "images", f"Imagem cena {sc.index + 1}", provider=r.provider, mode="mock" if r.is_mock else "live",
            references=len(refs))
    add_cost(job, r)
    key = f"users/{job.user_id}/projects/{project.id}/images/{sc.id}-{job.id}.png"
    registry.get_storage().put_file(path, key, "image/png")
    a = VideoAsset(user_id=job.user_id, project_id=project.id, scene_id=sc.id, kind="image", storage_key=key,
                   content_type="image/png", size_bytes=os.path.getsize(path), is_mock=r.is_mock)
    db.add(a)
    db.flush()
    sc.image_asset_id = a.id


def _key(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()[:32]


def _render(db: Session, job: GenerationJob, project: VideoProject, scenes: list[VideoScene], work: str) -> None:
    storage = registry.get_storage()
    aspect = project.settings.get("aspect", "9:16")
    set_stage(db, job, "voice", 60, "Sintetizando narração")
    tts, anim = registry.get_tts(), registry.get_animation()
    items = []
    for sc in scenes:
        if not sc.image_asset_id:
            raise TechnicalError(f"Cena {sc.index + 1} sem imagem", code="missing_image", stage="render")
        img_asset = db.get(VideoAsset, sc.image_asset_id)
        img_path = os.path.join(work, f"in_{sc.index}.png")
        storage.get_file(img_asset.storage_key, img_path)
        audio_path = os.path.join(work, f"voice_{sc.index}.mp3")
        meta = dict(sc.meta or {})
        # Narração e animação só são refeitas quando a cena mudou: edições de legenda/música/texto de outra
        # cena reaproveitam o que já foi gerado (o preço da edição cobre apenas o novo render).
        tts_key = _key(sc.narration or "", project.settings.get("voice"), project.settings.get("language", "pt-BR"), sc.duration_seconds)
        if meta.get("tts_key") == tts_key and (meta.get("tts_silent") or sc.audio_asset_id):
            silent = bool(meta.get("tts_silent"))
            if not silent:
                storage.get_file(db.get(VideoAsset, sc.audio_asset_id).storage_key, audio_path)
            tts_info = "reaproveitada"
        else:
            t = tts.synthesize(text=sc.narration or "", voice=project.settings.get("voice"), language=project.settings.get("language", "pt-BR"),
                               out_path=audio_path, duration_hint=sc.duration_seconds or 5)
            add_cost(job, t)
            silent = bool(t.data.get("silent"))
            sc.audio_asset_id = None
            if not silent:
                key = f"users/{job.user_id}/projects/{project.id}/voice/{sc.id}-{job.id}.mp3"
                storage.put_file(audio_path, key, "audio/mpeg")
                aa = VideoAsset(user_id=job.user_id, project_id=project.id, scene_id=sc.id, kind="audio", storage_key=key,
                                content_type="audio/mpeg", size_bytes=os.path.getsize(audio_path), is_mock=t.is_mock)
                db.add(aa)
                db.flush()
                sc.audio_asset_id = aa.id
            meta.update(tts_key=tts_key, tts_silent=silent)
            tts_info = f"TTS={t.provider}" + (" (mock)" if t.is_mock else "")
        # Animação: o MP4 gerado pelo provedor é guardado (scene_video) e usado no render; sem arquivo (mock),
        # o render aplica zoom suave na imagem. Animação já paga é reaproveitada enquanto imagem/duração não mudam.
        anim_key = _key(str(sc.image_asset_id), sc.duration_seconds, aspect)
        anim_path = os.path.join(work, f"anim_{sc.index}.mp4")
        video = None
        if meta.get("anim_key") == anim_key:
            if sc.output_asset_id and (va := db.get(VideoAsset, sc.output_asset_id)):
                storage.get_file(va.storage_key, anim_path)
                video = anim_path
            anim_info = "reaproveitada"
        else:
            a = anim.animate(image_path=img_path, duration_seconds=sc.duration_seconds or 5, aspect=aspect, out_path=anim_path)
            job.provider_cost_cents += a.cost_cents
            sc.output_asset_id = None
            if os.path.isfile(anim_path) and os.path.getsize(anim_path) > 0:
                key = f"users/{job.user_id}/projects/{project.id}/animations/{sc.id}-{job.id}.mp4"
                storage.put_file(anim_path, key, "video/mp4")
                va = VideoAsset(user_id=job.user_id, project_id=project.id, scene_id=sc.id, kind="scene_video", storage_key=key,
                                content_type="video/mp4", size_bytes=os.path.getsize(anim_path), is_mock=a.is_mock)
                db.add(va)
                db.flush()
                sc.output_asset_id = va.id
                video = anim_path
            meta["anim_key"] = anim_key
            anim_info = f"animação={a.provider}" + (" (mock)" if a.is_mock else "")
        sc.meta = meta
        add_log(job, "voice", f"Cena {sc.index + 1}: narração {tts_info}, {anim_info}")
        items.append({"image": img_path, "video": video, "duration": float(sc.duration_seconds or 5),
                      "caption": sc.caption or sc.narration, "audio": None if silent else audio_path})
    set_stage(db, job, "render", 80, "Renderizando vídeo final")
    if ffmpeg.available():
        out = os.path.join(work, "final.mp4")
        ffmpeg.render_story(items, out, aspect, work, watermark="MOCK" if job.is_mock else None)
        key = f"users/{job.user_id}/projects/{project.id}/renders/{job.id}.mp4"
        storage.put_file(out, key, "video/mp4")
        asset = VideoAsset(user_id=job.user_id, project_id=project.id, kind="render", storage_key=key, content_type="video/mp4",
                           size_bytes=os.path.getsize(out), duration_seconds=sum(i["duration"] for i in items), is_mock=job.is_mock)
    else:
        if get_settings().AI_PROVIDER_MODE != "mock":
            raise TechnicalError("FFmpeg indisponível para render", code="render_unavailable", stage="render")
        out = os.path.join(work, "final.json")
        Path(out).write_text(json.dumps({
            "mock": True, "note": "Prévia mock — FFmpeg indisponível; nenhum vídeo real foi gerado.",
            "title": (project.script or {}).get("title"), "aspect": aspect,
            "scenes": [{"index": s.index, "duration": s.duration_seconds, "caption": s.caption} for s in scenes],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        key = f"users/{job.user_id}/projects/{project.id}/renders/{job.id}.json"
        storage.put_file(out, key, "application/json")
        asset = VideoAsset(user_id=job.user_id, project_id=project.id, kind="manifest", storage_key=key,
                           content_type="application/json", size_bytes=os.path.getsize(out), is_mock=True)
    db.add(asset)
    db.flush()
    set_stage(db, job, "delivery", 95, "Entregando arquivo final", asset_id=str(asset.id))
    job.output_asset_id = asset.id
    for sc in scenes:
        sc.dirty, sc.status = [], "ready"
    project.status = "completed"
    project.thumbnail_asset_id = scenes[0].image_asset_id if scenes else None


def handle_generate(db: Session, job: GenerationJob) -> None:
    project = db.get(VideoProject, job.project_id)
    scenes = story_scenes(db, project)
    work = _work_dir(job.id)
    try:
        for i, sc in enumerate(scenes):
            set_stage(db, job, "images", 5 + int(50 * i / max(1, len(scenes))), f"Gerando imagem {i + 1}/{len(scenes)}")
            _gen_image(db, job, project, sc, work)
        _render(db, job, project, scenes, work)
        job.result = {"scenes": len(scenes)}
        final = cost_engine.final_credits(mode=(job.params or {}).get("cost_mode", "table"), reserved=job.cost_credits,
                                          provider_cost_cents=0 if job.is_mock else job.provider_cost_cents)
        if final is not None:
            job.result["final_credits"] = final
        db.flush()
    finally:
        shutil.rmtree(work, ignore_errors=True)


def handle_edit(db: Session, job: GenerationJob) -> None:
    project = db.get(VideoProject, job.project_id)
    scenes = story_scenes(db, project)
    work = _work_dir(job.id)
    try:
        if job.params.get("edit_type") == "scene_image":
            sc = next((s for s in scenes if str(s.id) == job.params["scene_id"]), None)
            if not sc:
                raise UserInputError("Cena não encontrada")
            set_stage(db, job, "images", 20, f"Regenerando imagem da cena {sc.index + 1}")
            _gen_image(db, job, project, sc, work)
        for sc in scenes:  # cenas novas (sem imagem) entram no custo apenas via scene_image/full
            if not sc.image_asset_id:
                raise UserInputError(f"A cena {sc.index + 1} não tem imagem: regenere a cena ou faça uma geração completa")
        _render(db, job, project, scenes, work)
        db.flush()
    finally:
        shutil.rmtree(work, ignore_errors=True)
