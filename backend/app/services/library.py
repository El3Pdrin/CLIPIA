"""Biblioteca unificada: enriquece projetos (thumbnail, duração, canal, créditos usados, situação no YouTube)
e lista arquivos por categoria. Tudo restrito ao dono; dados reais do banco, nada estimado."""
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (CommunityPost, CreditReservation, GenerationJob, VideoAsset, VideoProject, VideoScene,
                        YoutubeChannel, YoutubePublication)
from app.providers import registry

# Categorias de arquivos: rótulo -> (tipos de asset, filtro de tipo de projeto ou None)
ASSET_CATEGORIES: dict[str, tuple[tuple[str, ...], str | None]] = {
    "youtube_videos": (("render",), "youtube"),
    "thumbnails": (("thumbnail",), None),
    "narrations": (("audio",), None),
    "scenes": (("image",), None),
    "videos_3d": (("render",), "stories"),
    "clips": (("clip",), "clips"),
}
YOUTUBE_FILTERS = ("published", "scheduled", "unpublished")


def _signed(key: str) -> str:
    return registry.get_storage().signed_url(key, get_settings().SIGNED_URL_TTL_SECONDS)


def youtube_filter(user_id, value: str):
    """Subconsulta de projetos por situação de publicação no YouTube."""
    pubs = select(YoutubePublication.project_id).where(YoutubePublication.user_id == user_id,
                                                        YoutubePublication.project_id.is_not(None))
    if value == "published":
        return VideoProject.id.in_(pubs.where(YoutubePublication.status == "published"))
    if value == "scheduled":
        return VideoProject.id.in_(pubs.where(YoutubePublication.status == "scheduled"))
    return (VideoProject.type == "youtube") & VideoProject.id.not_in(pubs.where(YoutubePublication.status.in_(("published", "scheduled"))))


def enrich(db: Session, user_id, projects: list[VideoProject]) -> dict[uuid.UUID, dict]:
    ids = [p.id for p in projects]
    if not ids:
        return {}
    credits = dict(db.execute(
        select(GenerationJob.project_id, func.coalesce(func.sum(CreditReservation.amount), 0))
        .join(CreditReservation, CreditReservation.job_id == GenerationJob.id)
        .where(GenerationJob.project_id.in_(ids), CreditReservation.status == "confirmed")
        .group_by(GenerationJob.project_id)).all())
    assets = list(db.scalars(select(VideoAsset).where(VideoAsset.project_id.in_(ids), VideoAsset.user_id == user_id,
                                                      VideoAsset.kind.in_(("render", "source", "thumbnail", "image", "clip")))
                             .order_by(VideoAsset.created_at.desc())))
    by_project: dict[uuid.UUID, list[VideoAsset]] = {}
    for a in assets:
        by_project.setdefault(a.project_id, []).append(a)
    pubs: dict[uuid.UUID, str] = {}
    for pid, st in db.execute(select(YoutubePublication.project_id, YoutubePublication.status)
                              .where(YoutubePublication.project_id.in_(ids)).order_by(YoutubePublication.created_at)):
        pubs[pid] = st
    posted = set(db.scalars(select(CommunityPost.project_id).where(CommunityPost.project_id.in_(ids), CommunityPost.status == "active")))
    channel_ids = {uuid.UUID(c) for p in projects if (c := (p.settings or {}).get("channel_id"))}
    channels = dict(db.execute(select(YoutubeChannel.id, YoutubeChannel.title).where(YoutubeChannel.id.in_(channel_ids),
                                                                                      YoutubeChannel.user_id == user_id)).all()) if channel_ids else {}
    by_id = {a.id: a for a in assets}
    out = {}
    for p in projects:
        mine = by_project.get(p.id, [])
        s = p.settings or {}
        thumb_id = s.get("thumbnail_asset_id") or p.thumbnail_asset_id
        thumb = by_id.get(uuid.UUID(str(thumb_id))) if thumb_id else None
        if thumb is None:
            thumb = next((a for a in mine if a.kind in ("thumbnail", "image") and a.content_type.startswith("image/")
                          and not (a.meta or {}).get("replaced_by")), None)
        main = next((a for a in mine if a.kind == "render"), None) or next((a for a in mine if a.kind == "source"), None)
        cid = s.get("channel_id")
        out[p.id] = {
            "thumbnail_url": _signed(thumb.storage_key) if thumb else None,
            "duration_seconds": main.duration_seconds if main else s.get("duration_seconds"),
            "channel": channels.get(uuid.UUID(cid)) if cid else None,
            "credits_used": int(credits.get(p.id, 0)),
            "files": len(mine),
            "youtube_status": pubs.get(p.id),
            "community_published": p.id in posted,
        }
    return out


def list_assets(db: Session, user_id, category: str, limit: int, offset: int) -> dict:
    kinds, ptype = ASSET_CATEGORIES[category]
    q = (select(VideoAsset, VideoProject).join(VideoProject, VideoAsset.project_id == VideoProject.id)
         .where(VideoAsset.user_id == user_id, VideoProject.user_id == user_id, VideoProject.deleted_at.is_(None),
                VideoAsset.kind.in_(kinds)))
    if ptype:
        q = q.where(VideoProject.type == ptype)
    if category in ("scenes", "narrations"):  # arquivos de cena (exclui capas, trilhas e prévias de voz)
        q = q.where(VideoAsset.scene_id.is_not(None))
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.execute(q.order_by(VideoAsset.created_at.desc()).limit(limit).offset(offset)).all()
    scene_ids = [a.scene_id for a, _ in rows if a.scene_id]
    scenes = dict(db.execute(select(VideoScene.id, VideoScene.index).where(VideoScene.id.in_(scene_ids))).all()) if scene_ids else {}
    items = [{
        "id": str(a.id), "kind": a.kind, "content_type": a.content_type, "duration_seconds": a.duration_seconds,
        "size_bytes": a.size_bytes, "is_mock": a.is_mock, "created_at": a.created_at.isoformat(), "url": _signed(a.storage_key),
        "scene_index": scenes.get(a.scene_id), "project": {"id": str(p.id), "title": p.title, "type": p.type},
    } for a, p in rows]
    return {"items": items, "total": total}
