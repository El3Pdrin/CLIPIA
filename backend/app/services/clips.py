"""AI Clips: upload/validação → transcrição → momentos → cortes → legendas →
reenquadramento → render FFmpeg → editor → export."""
import json
import os
import shutil
import tempfile
import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, NotFound, ProviderNotConfigured, TechnicalError, UserInputError
from app.media import ffmpeg
from app.models import CommunityPost, GenerationJob, User, VideoAsset, VideoEdit, VideoProject, VideoScene, YoutubePublication
from app.providers import registry
from app.services import pricing
from app.services.jobs import add_cost, add_log, assert_project_idle, create_job, set_stage

ALLOWED = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm", ".mkv": "video/x-matroska"}


def _work_dir(job_id) -> str:
    d = Path(get_settings().WORK_DIR) / str(job_id)
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


def _check_magic(head: bytes, ext: str) -> bool:
    if ext in (".mp4", ".mov"):
        return len(head) >= 12 and head[4:8] in (b"ftyp", b"moov", b"wide", b"mdat", b"free")
    return head[:4] == b"\x1a\x45\xdf\xa3"  # EBML (webm/mkv)


def ensure_render_available() -> None:
    if not ffmpeg.available() and get_settings().AI_PROVIDER_MODE != "mock":
        raise ProviderNotConfigured("Render (FFmpeg) aguardando configuração no servidor")


def source_asset(db: Session, project: VideoProject) -> VideoAsset:
    a = db.scalar(
        select(VideoAsset).where(VideoAsset.project_id == project.id, VideoAsset.kind == "source").order_by(VideoAsset.created_at.desc())
    )
    if not a:
        raise UserInputError("Envie um vídeo antes de continuar", code="no_source")
    return a


def _assert_idle(db: Session, project: VideoProject) -> None:
    busy = db.scalar(select(GenerationJob.id).where(GenerationJob.project_id == project.id,
                                                    GenerationJob.status.in_(("queued", "running"))).limit(1))
    if busy is not None:
        raise Conflict("Já existe um processamento em andamento neste projeto. Aguarde a conclusão.", code="project_busy")


def processed_source(db: Session, project: VideoProject) -> VideoAsset:
    """Vídeo de onde os cortes atuais foram extraídos (não o último enviado)."""
    sid = (project.settings or {}).get("clips_source_asset_id")
    a = db.get(VideoAsset, uuid.UUID(sid)) if sid else None
    return a if a is not None and a.project_id == project.id and a.kind == "source" else source_asset(db, project)


def upload_source(db: Session, user: User, project: VideoProject, file: UploadFile) -> VideoAsset:
    s = get_settings()
    _assert_idle(db, project)  # o vídeo orçado não pode ser trocado durante o processamento
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise UserInputError("Formato não suportado. Use MP4, MOV, WEBM ou MKV.", code="invalid_format")
    ensure_render_available()
    max_bytes = s.MAX_UPLOAD_MB * 1024 * 1024
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
    size = 0
    try:
        head = file.file.read(64)
        if not _check_magic(head, ext):
            raise UserInputError("O conteúdo do arquivo não corresponde a um vídeo válido", code="invalid_media")
        tmp.write(head)
        size = len(head)
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            if size > max_bytes:
                raise UserInputError(f"Arquivo excede {s.MAX_UPLOAD_MB} MB", code="file_too_large")
            tmp.write(chunk)
        tmp.close()
        meta = {"original_name": (file.filename or "")[:200]}
        if ffmpeg.available():
            info = ffmpeg.probe(tmp.name)
            meta["has_audio"] = info["has_audio"]
        else:  # somente em modo mock, sem FFmpeg local
            info = {"duration": 60.0, "width": 1920, "height": 1080}
            meta["duration_estimated"] = True
        if info["duration"] <= 0:
            raise UserInputError("Não foi possível ler a duração do vídeo", code="invalid_media")
        if info["duration"] > s.MAX_UPLOAD_MINUTES * 60:
            raise UserInputError(f"Vídeo excede {s.MAX_UPLOAD_MINUTES} minutos", code="too_long")
        asset_id = uuid.uuid4()
        key = f"users/{user.id}/projects/{project.id}/source/{asset_id}{ext}"
        registry.get_storage().put_file(tmp.name, key, ALLOWED[ext])
        asset = VideoAsset(
            id=asset_id, user_id=user.id, project_id=project.id, kind="source", storage_key=key,
            content_type=ALLOWED[ext], size_bytes=size, duration_seconds=info["duration"],
            width=info["width"], height=info["height"], meta=meta,
        )
        db.add(asset)
        project.settings = {**(project.settings or {}), "source_asset_id": str(asset_id)}
        project.status = "uploaded"
        db.commit()
        return asset
    finally:
        try:
            tmp.close()
            os.unlink(tmp.name)
        except OSError:
            pass


def create_from_render(db: Session, user: User, origin: VideoProject, render: VideoAsset) -> VideoProject:
    """Cria um projeto de clipes a partir do vídeo final de outra produção, reaproveitando o arquivo já
    armazenado (sem novo upload nem cobrança). Só o processamento posterior consome créditos."""
    if render.user_id != user.id or render.project_id != origin.id or render.kind != "render" \
            or not render.content_type.startswith("video/"):
        raise UserInputError("Finalize o vídeo (MP4) antes de transformá-lo em clipes", code="no_render")
    if (render.duration_seconds or 0) > get_settings().MAX_UPLOAD_MINUTES * 60:
        raise UserInputError(f"Vídeo excede {get_settings().MAX_UPLOAD_MINUTES} minutos", code="too_long")
    existing_id = (origin.settings or {}).get("clips_project_id")
    if existing_id:
        existing = db.get(VideoProject, uuid.UUID(existing_id))
        if existing and existing.user_id == user.id and not existing.deleted_at:
            src = db.scalar(select(VideoAsset).where(VideoAsset.project_id == existing.id, VideoAsset.kind == "source")
                            .order_by(VideoAsset.created_at.desc()))
            if src and src.storage_key == render.storage_key:
                return existing
    project = VideoProject(user_id=user.id, type="clips", title=f"Clipes — {origin.title}"[:200], status="uploaded",
                           settings={"origin": {"type": origin.type, "project_id": str(origin.id), "asset_id": str(render.id)}})
    db.add(project)
    db.flush()
    asset = VideoAsset(user_id=user.id, project_id=project.id, kind="source", storage_key=render.storage_key,
                       content_type=render.content_type, size_bytes=render.size_bytes, duration_seconds=render.duration_seconds,
                       width=render.width, height=render.height,
                       meta={"original_name": f"{origin.title[:180]}.mp4", "origin_asset_id": str(render.id), "shared_file": True})
    db.add(asset)
    db.flush()
    project.settings = {**project.settings, "source_asset_id": str(asset.id)}
    origin.settings = {**(origin.settings or {}), "clips_project_id": str(project.id)}
    db.commit()
    return project


CUSTOM_CAPTION_STYLES = {"karaoke"}  # estilo animado palavra a palavra = legenda personalizada


def _breakdown(src, options: dict | None, cut_seconds: list[float] | None = None) -> list[dict]:
    o = options or {}
    return pricing.clips_breakdown(
        source_seconds=src.duration_seconds, clip_count=o.get("clip_count", 5), cut_seconds=cut_seconds,
        max_seconds=o.get("max_seconds", 60), captions=o.get("captions", True), aspect=o.get("aspect"),
        source_width=src.width, source_height=src.height,
        custom_captions=bool(o.get("captions", True)) and o.get("caption_style") in CUSTOM_CAPTION_STYLES)


def quote(db: Session, project: VideoProject, options: dict | None = None) -> tuple[int, list[dict]]:
    """Estimativa (teto) mostrada antes da confirmação; o valor final nunca a ultrapassa."""
    items = _breakdown(source_asset(db, project), options)
    return sum(i["credits"] for i in items), items


def start_process(db: Session, user: User, project: VideoProject, options: dict, idem_key: str) -> GenerationJob:
    if options["max_seconds"] < options["min_seconds"]:
        raise UserInputError("Duração máxima deve ser maior que a mínima")
    registry.assert_enabled(db, "transcription", "llm", "storage")
    assert_project_idle(db, user, project, idem_key)
    tr = registry.get_transcription()
    if not tr.configured():
        raise ProviderNotConfigured("Transcrição aguardando configuração")
    ensure_render_available()
    src = source_asset(db, project)
    cost = sum(i["credits"] for i in _breakdown(src, options))
    # O job processa exatamente o vídeo que foi orçado, mesmo que outro seja enviado depois.
    job, created = create_job(
        db, user=user, project=project, type_="clips_process", cost=cost,
        params={**options, "source_asset_id": str(src.id)}, idem_key=idem_key,
        is_mock=tr.is_mock or registry.get_llm().is_mock,
    )
    if created:
        project.settings = {**(project.settings or {}), "clips_options": options}
        db.commit()
    return job, created


def _clip_segments(transcript: list[dict], start: float, end: float) -> list[dict]:
    out = []
    for seg in transcript:
        if seg["end"] <= start or seg["start"] >= end:
            continue
        item = {"start": max(0, seg["start"] - start), "end": min(end, seg["end"]) - start, "text": seg["text"]}
        if seg.get("words"):
            item["words"] = [{"start": round(w["start"] - start, 3), "end": round(min(end, w["end"]) - start, 3), "text": w["text"]}
                             for w in seg["words"] if w["start"] >= start and w["start"] < end]
        out.append(item)
    return out


def _custom_caption(db: Session, scene: VideoScene) -> bool:
    """Legenda editada pelo usuário NESTE corte (não vale para os demais cortes do projeto)."""
    if (scene.meta or {}).get("caption_custom"):
        return True
    # edições anteriores à marcação por corte: o histórico de edições diz se a legenda deste corte foi alterada
    edits = db.scalars(select(VideoEdit.payload).where(VideoEdit.scene_id == scene.id, VideoEdit.edit_type == "clip_edit"))
    return any("caption" in (p or {}) for p in edits)


def _render_one(db: Session, job: GenerationJob, project: VideoProject, scene: VideoScene, src_path: str | None,
                transcript: list[dict], opts: dict, work: str) -> None:
    storage = registry.get_storage()
    mock_flag = job.is_mock
    if ffmpeg.available() and src_path:
        out = os.path.join(work, f"clip_{scene.index}.mp4")
        srt = None
        if opts.get("captions", True):
            segs = _clip_segments(transcript, scene.start_seconds, scene.end_seconds)
            if scene.caption and scene.caption.strip() and _custom_caption(db, scene):
                segs = [{"start": 0, "end": scene.end_seconds - scene.start_seconds, "text": scene.caption}]
            if segs and opts.get("caption_style") in CUSTOM_CAPTION_STYLES and all(s.get("words") for s in segs):
                srt = os.path.join(work, f"clip_{scene.index}.ass")  # karaokê: palavra a palavra no tempo da fala
                ffmpeg.write_ass_karaoke(segs, srt)
            elif segs:
                srt = os.path.join(work, f"clip_{scene.index}.srt")
                ffmpeg.write_srt(segs, srt)
        ffmpeg.cut_clip(src_path, out, scene.start_seconds, scene.end_seconds, opts.get("aspect", "9:16"), scene.reframe_x,
                        srt, opts.get("caption_style", "bold"), watermark="MOCK" if mock_flag else None)
        key = f"users/{job.user_id}/projects/{project.id}/clips/{scene.id}-{job.id}.mp4"
        storage.put_file(out, key, "video/mp4")
        asset = VideoAsset(user_id=job.user_id, project_id=project.id, scene_id=scene.id, kind="clip", storage_key=key,
                           content_type="video/mp4", size_bytes=os.path.getsize(out),
                           duration_seconds=scene.end_seconds - scene.start_seconds, is_mock=mock_flag)
    else:
        if get_settings().AI_PROVIDER_MODE != "mock":
            raise TechnicalError("FFmpeg indisponível para render", code="render_unavailable", stage="render")
        out = os.path.join(work, f"clip_{scene.index}.json")
        Path(out).write_text(json.dumps({
            "mock": True, "note": "Prévia mock — FFmpeg indisponível; nenhum vídeo real foi gerado.",
            "clip": {"start": scene.start_seconds, "end": scene.end_seconds, "aspect": opts.get("aspect"),
                     "reframe_x": scene.reframe_x, "caption": scene.caption},
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        key = f"users/{job.user_id}/projects/{project.id}/clips/{scene.id}-{job.id}.json"
        storage.put_file(out, key, "application/json")
        asset = VideoAsset(user_id=job.user_id, project_id=project.id, scene_id=scene.id, kind="manifest", storage_key=key,
                           content_type="application/json", size_bytes=os.path.getsize(out), is_mock=True)
    db.add(asset)
    db.flush()
    scene.output_asset_id = asset.id
    scene.status = "ready"
    scene.dirty = []
    job.output_asset_id = asset.id


def _load_inputs(db: Session, job: GenerationJob, project: VideoProject, work: str) -> tuple[VideoAsset, str | None]:
    pinned = (job.params or {}).get("source_asset_id")
    src = db.get(VideoAsset, uuid.UUID(pinned)) if pinned else source_asset(db, project)
    if src is None or src.project_id != project.id or src.kind != "source":
        raise TechnicalError("Vídeo de origem orçado não encontrado", code="source_missing", stage="download")
    src_path = None
    if ffmpeg.available():
        src_path = os.path.join(work, "source" + Path(src.storage_key).suffix)
        registry.get_storage().get_file(src.storage_key, src_path)
    return src, src_path


def _load_transcript(db: Session, project: VideoProject, work: str) -> list[dict]:
    a = db.scalar(select(VideoAsset).where(VideoAsset.project_id == project.id, VideoAsset.kind == "transcript")
                  .order_by(VideoAsset.created_at.desc()))
    if not a:
        return []
    p = os.path.join(work, "transcript.json")
    registry.get_storage().get_file(a.storage_key, p)
    return json.loads(Path(p).read_text(encoding="utf-8"))


def handle_process(db: Session, job: GenerationJob) -> None:
    project = db.get(VideoProject, job.project_id)
    opts = job.params
    work = _work_dir(job.id)
    try:
        set_stage(db, job, "download", 5, "Preparando vídeo de origem")
        src, src_path = _load_inputs(db, job, project, work)
        # cortes deste processamento pertencem a este vídeo: renders posteriores usam sempre a mesma origem
        project.settings = {**(project.settings or {}), "clips_source_asset_id": str(src.id)}

        set_stage(db, job, "transcribe", 15, "Transcrevendo áudio")
        tr = registry.get_transcription()
        r = tr.transcribe(media_path=src_path or "", duration_seconds=src.duration_seconds or 60, language=opts.get("language", "pt-BR"))
        transcript = r.data["segments"]
        add_log(job, "transcribe", f"{len(transcript)} segmentos", provider=r.provider, mode="mock" if r.is_mock else "live")
        add_cost(job, r)
        if not transcript:
            raise UserInputError("Nenhuma fala foi identificada no áudio do vídeo")
        tpath = os.path.join(work, "transcript.json")
        Path(tpath).write_text(json.dumps(transcript, ensure_ascii=False), encoding="utf-8")
        tkey = f"users/{job.user_id}/projects/{project.id}/transcript-{job.id}.json"
        registry.get_storage().put_file(tpath, tkey, "application/json")
        db.add(VideoAsset(user_id=job.user_id, project_id=project.id, kind="transcript", storage_key=tkey,
                          content_type="application/json", size_bytes=os.path.getsize(tpath), is_mock=r.is_mock))

        set_stage(db, job, "detect", 35, "Detectando melhores momentos")
        llm = registry.get_llm()
        m = llm.detect_moments(transcript=transcript, clip_count=opts["clip_count"], min_seconds=opts["min_seconds"],
                               max_seconds=opts["max_seconds"], language=opts.get("language", "pt-BR"))
        add_log(job, "detect", f"{len(m.data['moments'])} momentos", provider=m.provider, mode="mock" if m.is_mock else "live",
                usage=m.data.get("usage"))
        add_cost(job, m)
        dur = src.duration_seconds or 60
        moments = []
        for mo in sorted(m.data["moments"], key=lambda x: -x.get("score", 0))[: opts["clip_count"]]:
            start = max(0.0, float(mo["start"]))
            end = min(dur, float(mo["end"]))
            if end - start < max(3, opts["min_seconds"]):
                continue
            if end - start > opts["max_seconds"]:
                end = start + opts["max_seconds"]
            moments.append({**mo, "start": start, "end": end})
        if not moments:
            raise TechnicalError("Nenhum momento válido detectado", code="no_moments", stage="detect")

        # Os cortes anteriores (já pagos) só saem depois que os novos ficarem prontos: se o reprocessamento falhar,
        # o usuário continua com eles. Os novos usam índices acima dos atuais até a troca.
        old_ids = list(db.scalars(select(VideoScene.id).where(VideoScene.project_id == project.id, VideoScene.kind == "clip")))
        base = (db.scalar(select(func.max(VideoScene.index)).where(VideoScene.project_id == project.id,
                                                                   VideoScene.kind == "clip")) or 0) + 1 if old_ids else 0
        scenes = []
        for i, mo in enumerate(sorted(moments, key=lambda x: x["start"])):
            text = " ".join(s["text"] for s in _clip_segments(transcript, mo["start"], mo["end"]))
            sc = VideoScene(project_id=project.id, kind="clip", index=base + i, title=mo["title"][:200], caption=text[:5000],
                            start_seconds=mo["start"], end_seconds=mo["end"], duration_seconds=mo["end"] - mo["start"],
                            score=float(mo.get("score", 0)), reframe_x=0.5, status="rendering")
            db.add(sc)
            scenes.append(sc)
        db.flush()

        for i, sc in enumerate(scenes):
            set_stage(db, job, "render", 45 + int(50 * i / len(scenes)), f"Renderizando corte {i + 1}/{len(scenes)}")
            _render_one(db, job, project, sc, src_path, transcript, opts, work)
        if old_ids:
            _retire_clips(db, old_ids)
            for i, sc in enumerate(scenes):
                sc.index = i
            db.flush()
        project.status = "ready"
        final_items = _breakdown(src, opts, [sc.duration_seconds or 0 for sc in scenes])
        # valor final pelos cortes realmente gerados; jobs.capture limita ao reservado e devolve a diferença
        job.result = {"clips": len(scenes), "final_credits": sum(i["credits"] for i in final_items), "final_items": final_items}
        db.flush()
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _retire_clips(db: Session, scene_ids: list) -> None:
    """Remove os cortes substituídos. Arquivos publicados (comunidade/YouTube) ou compartilhados são preservados;
    os demais só são apagados do armazenamento depois do commit (um rollback não deixa registro sem arquivo)."""
    assets = list(db.scalars(select(VideoAsset).where(VideoAsset.scene_id.in_(scene_ids),
                                                      VideoAsset.kind.in_(("clip", "manifest")))))
    ids = [a.id for a in assets]
    keep = set()
    if ids:
        keep |= set(db.scalars(select(CommunityPost.asset_id).where(CommunityPost.asset_id.in_(ids))))
        keep |= set(db.scalars(select(YoutubePublication.video_asset_id).where(YoutubePublication.video_asset_id.in_(ids))))
    for a in assets:
        if a.id in keep:
            continue
        shared = db.scalar(select(VideoAsset.id).where(VideoAsset.storage_key == a.storage_key, VideoAsset.id != a.id).limit(1))
        if shared is None:
            db.info.setdefault("delete_after_commit", []).append(a.storage_key)
        db.delete(a)
    for sc in db.scalars(select(VideoScene).where(VideoScene.id.in_(scene_ids))):
        db.delete(sc)
    db.flush()


@event.listens_for(Session, "after_commit")
def _delete_files_after_commit(session: Session) -> None:
    keys = session.info.pop("delete_after_commit", None)
    if not keys:
        return
    storage = registry.get_storage()
    for key in keys:
        try:
            storage.delete(key)
        except Exception:  # noqa: BLE001 - arquivo órfão não é acessível; não desfaz o que já foi confirmado
            pass


@event.listens_for(Session, "after_soft_rollback")
def _forget_files_on_rollback(session: Session, previous_transaction) -> None:
    session.info.pop("delete_after_commit", None)


# ---------- Editor ----------
def get_clip(db: Session, user: User, scene_id) -> tuple[VideoScene, VideoProject]:
    sc = db.get(VideoScene, scene_id)
    if not sc or sc.kind != "clip":
        raise NotFound("Corte não encontrado")
    p = db.get(VideoProject, sc.project_id)
    if not p or p.user_id != user.id or p.deleted_at:
        raise NotFound("Corte não encontrado")
    return sc, p


def plan_clip_edit(db: Session, sc: VideoScene, project: VideoProject, data: dict) -> tuple[dict, list[str], int]:
    """Calcula alterações, o que reprocessar e o custo adicional (backend decide)."""
    changes, reprocess = {}, set(sc.dirty or [])
    start = data.get("start_seconds", sc.start_seconds)
    end = data.get("end_seconds", sc.end_seconds)
    if start is None or end is None:
        raise UserInputError("Intervalo inválido")
    if (start, end) != (sc.start_seconds, sc.end_seconds):
        dur = processed_source(db, project).duration_seconds or 0
        if end <= start or end - start < 3 or end - start > 180 or (dur and end > dur + 0.01):
            raise UserInputError("Intervalo inválido: o corte deve ter entre 3s e 180s dentro do vídeo")
        changes |= {"start_seconds": start, "end_seconds": end, "duration_seconds": end - start}
        reprocess.add("trim")
    if data.get("caption") is not None and data["caption"] != sc.caption:
        changes["caption"] = data["caption"]
        reprocess.add("caption")
    if data.get("reframe_x") is not None and data["reframe_x"] != sc.reframe_x:
        changes["reframe_x"] = data["reframe_x"]
        reprocess.add("reframe")
    if data.get("title") is not None and data["title"] != sc.title:
        changes["title"] = data["title"]
    cost = pricing.edit_prices()["clip_trim"] if "trim" in reprocess else 0
    return changes, sorted(reprocess), cost


def apply_clip_edit(db: Session, user: User, sc: VideoScene, project: VideoProject, changes: dict, reprocess: list[str]) -> VideoScene:
    for k, v in changes.items():
        setattr(sc, k, v)
    if "caption" in changes:
        sc.meta = {**(sc.meta or {}), "caption_custom": True}
        custom = set((project.settings or {}).get("custom", []))
        custom.add("caption_custom")
        project.settings = {**project.settings, "custom": sorted(custom)}
    sc.dirty = reprocess
    if reprocess:
        sc.status = "edited"
    db.add(VideoEdit(project_id=project.id, user_id=user.id, scene_id=sc.id, edit_type="clip_edit",
                     payload={k: v for k, v in changes.items()}, cost_credits=0))
    db.commit()
    return sc


def start_render(db: Session, user: User, sc: VideoScene, project: VideoProject, idem_key: str):
    registry.assert_enabled(db, "storage")
    # bloqueia durante o processamento do projeto ou um render da mesma cena (cortes diferentes podem renderizar juntos)
    assert_project_idle(db, user, project, idem_key, types=("clips_process", "clips_import", "clips_render"), scene_id=sc.id)
    ensure_render_available()
    cost = pricing.edit_prices()["clip_trim"] if "trim" in (sc.dirty or []) else 0
    src = processed_source(db, project)
    job, created = create_job(db, user=user, project=project, type_="clips_render", cost=cost,
                              params={"scene_id": str(sc.id), "reprocess": sc.dirty or [], "source_asset_id": str(src.id)},
                              idem_key=idem_key,
                              is_mock=registry.get_transcription().is_mock)
    if created:
        db.add(VideoEdit(project_id=project.id, user_id=user.id, scene_id=sc.id, edit_type="clip_render",
                         payload={"reprocess": sc.dirty or []}, cost_credits=cost, job_id=job.id))
        db.commit()
    return job, created


def handle_render(db: Session, job: GenerationJob) -> None:
    project = db.get(VideoProject, job.project_id)
    sc = db.get(VideoScene, uuid.UUID(job.params["scene_id"]))
    opts = (project.settings or {}).get("clips_options", {"aspect": "9:16", "captions": True, "caption_style": "bold"})
    work = _work_dir(job.id)
    try:
        set_stage(db, job, "download", 10, "Preparando vídeo de origem")
        _, src_path = _load_inputs(db, job, project, work)
        transcript = _load_transcript(db, project, work)
        set_stage(db, job, "render", 40, "Renderizando corte")
        _render_one(db, job, project, sc, src_path, transcript, opts, work)
        project.status = "ready"
        db.flush()
    finally:
        shutil.rmtree(work, ignore_errors=True)
