"""Rotas AI Clips e AI Stories."""
import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from app.api.user_routes import owned_project, project_detail
from app.core.db import get_db
from app.core.deps import current_user, idempotency_key
from app.core.ratelimit import limiter
from app.models import GenerationJob, User
from app.schemas import (
    AssetOut,
    ClipsProcessIn,
    ClipUpdateIn,
    ImportCheckIn,
    ImportCheckOut,
    ImportIn,
    EditQuoteOut,
    JobOut,
    ProjectDetailOut,
    QuoteOut,
    SceneOut,
    StoryEditIn,
    StoryScript,
    StoryScriptIn,
    StoryScriptUpdateIn,
)
from app.services import clips, credits, media_import, stories
from app.services.jobs import enqueue

router = APIRouter()
_gen_limit = Depends(limiter("generate"))


def _start(db: Session, job: GenerationJob, created: bool) -> JobOut:
    if created:
        enqueue(job.id)
        db.refresh(job)
    return JobOut.model_validate(job)


def _quote(db: Session, user: User, cost: int, breakdown: list[dict]) -> QuoteOut:
    w = credits.get_wallet(db, user.id)
    return QuoteOut(credits=cost, breakdown=breakdown, balance=w.balance, sufficient=w.balance >= cost)


# ---------- Clips ----------
@router.post("/clips/projects/{project_id}/upload", response_model=AssetOut, status_code=201, tags=["clips"],
             dependencies=[Depends(limiter("upload"))])
def upload(project_id: uuid.UUID, file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = owned_project(db, user, project_id, "clips")
    return clips.upload_source(db, user, p, file)


@router.post("/clips/projects/{project_id}/import/check", response_model=ImportCheckOut, tags=["clips"],
             dependencies=[Depends(limiter("upload"))])
def import_check(project_id: uuid.UUID, data: ImportCheckIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Valida o link e confirma que o vídeo existe e é público (não baixa nada, não consome créditos)."""
    owned_project(db, user, project_id, "clips")
    ref = media_import.parse_url(data.url, expected=data.platform)
    media_import.ensure_available(db)
    return ImportCheckOut(**media_import.fetch_metadata(ref), available=True)


@router.post("/clips/projects/{project_id}/import", response_model=JobOut, status_code=202, tags=["clips"],
             dependencies=[Depends(limiter("upload"))])
def import_source(project_id: uuid.UUID, data: ImportIn, user: User = Depends(current_user),
                  key: str = Depends(idempotency_key), db: Session = Depends(get_db)):
    """Importa o vídeo do link como vídeo de origem do projeto (job sem custo)."""
    p = owned_project(db, user, project_id, "clips")
    job, created = media_import.start_import(db, user, p, data.url, data.platform, key)
    return _start(db, job, created)


@router.post("/clips/projects/{project_id}/quote", response_model=QuoteOut, tags=["clips"])
def clips_quote(project_id: uuid.UUID, data: ClipsProcessIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = owned_project(db, user, project_id, "clips")
    cost, br = clips.quote(db, p, data.model_dump())
    return _quote(db, user, cost, br)


@router.post("/clips/projects/{project_id}/process", response_model=JobOut, status_code=202, tags=["clips"], dependencies=[_gen_limit])
def clips_process(project_id: uuid.UUID, data: ClipsProcessIn, user: User = Depends(current_user),
                  key: str = Depends(idempotency_key), db: Session = Depends(get_db)):
    p = owned_project(db, user, project_id, "clips")
    job, created = clips.start_process(db, user, p, data.model_dump(), key)
    return _start(db, job, created)


@router.patch("/clips/clips/{scene_id}", tags=["clips"], responses={200: {"model": SceneOut}})
def clip_update(scene_id: uuid.UUID, data: ClipUpdateIn, dry_run: bool = Query(False), user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    sc, p = clips.get_clip(db, user, scene_id)
    changes, reprocess, cost = clips.plan_clip_edit(db, sc, p, data.model_dump(exclude_none=True))
    if dry_run:
        reason = "Ajuste de corte exige novo recorte" if cost else "Edição textual/legenda/enquadramento: sem custo"
        return EditQuoteOut(credits=cost, reprocess=reprocess, reason=reason)
    return SceneOut.model_validate(clips.apply_clip_edit(db, user, sc, p, changes, reprocess))


@router.post("/clips/clips/{scene_id}/render", response_model=JobOut, status_code=202, tags=["clips"], dependencies=[_gen_limit])
def clip_render(scene_id: uuid.UUID, user: User = Depends(current_user), key: str = Depends(idempotency_key),
                db: Session = Depends(get_db)):
    sc, p = clips.get_clip(db, user, scene_id)
    job, created = clips.start_render(db, user, sc, p, key)
    return _start(db, job, created)


# ---------- Stories ----------
@router.post("/stories/projects/{project_id}/script", response_model=JobOut, status_code=202, tags=["stories"], dependencies=[_gen_limit])
def story_script(project_id: uuid.UUID, data: StoryScriptIn, user: User = Depends(current_user),
                 key: str = Depends(idempotency_key), db: Session = Depends(get_db)):
    p = owned_project(db, user, project_id, "stories")
    job, created = stories.start_script(db, user, p, data.model_dump(mode="json"), key)
    return _start(db, job, created)


@router.put("/stories/projects/{project_id}/script", response_model=ProjectDetailOut, tags=["stories"])
def story_script_update(project_id: uuid.UUID, data: StoryScriptUpdateIn, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    p = owned_project(db, user, project_id, "stories")
    script = StoryScript(title=data.title, logline=data.logline or data.title, scenes=data.scenes)
    stories.update_script(db, user, p, script)
    return project_detail(db, p)


@router.post("/stories/projects/{project_id}/quote", response_model=QuoteOut, tags=["stories"])
def story_quote(project_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = owned_project(db, user, project_id, "stories")
    cost, br = stories.quote(db, p)
    return _quote(db, user, cost, br)


@router.post("/stories/projects/{project_id}/generate", response_model=JobOut, status_code=202, tags=["stories"], dependencies=[_gen_limit])
def story_generate(project_id: uuid.UUID, user: User = Depends(current_user), key: str = Depends(idempotency_key),
                   db: Session = Depends(get_db)):
    p = owned_project(db, user, project_id, "stories")
    job, created = stories.start_generate(db, user, p, key)
    return _start(db, job, created)


@router.post("/stories/projects/{project_id}/edits", tags=["stories"], dependencies=[_gen_limit],
             responses={200: {"model": EditQuoteOut}, 202: {"model": JobOut}})
def story_edit(project_id: uuid.UUID, data: StoryEditIn, user: User = Depends(current_user), key: str = Depends(idempotency_key),
               db: Session = Depends(get_db)):
    p = owned_project(db, user, project_id, "stories")
    if data.dry_run:
        cost, reprocess, reason = stories.plan_edit(db, p, data.edit_type, data.scene_id)
        return EditQuoteOut(credits=cost, reprocess=reprocess, reason=reason)
    job, created = stories.start_edit(db, user, p, data.edit_type, data.scene_id, data.payload, key)
    return _start(db, job, created)
