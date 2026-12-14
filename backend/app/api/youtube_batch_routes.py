"""Produções em Lote do Estúdio YouTube."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import current_user, require_tool
from app.core.ratelimit import limiter
from app.models import User, YoutubeBatchJob
from app.services import youtube_batch as batches

router = APIRouter(prefix="/youtube/batches", tags=["youtube-batches"])


class StartIn(BaseModel):
    strategy: Literal["all", "partial"] = "all"


class OrderIn(BaseModel):
    ids: list[uuid.UUID]


class RetryIn(BaseModel):
    item_id: uuid.UUID | None = None


class PreviewIn(BaseModel):
    import_text: str = Field("", max_length=20000)


@router.get("")
def list_batches(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(YoutubeBatchJob).where(YoutubeBatchJob.user_id == user.id).order_by(YoutubeBatchJob.created_at.desc()).limit(100))
    return {"items": [batches.serialize(db, user, b, detail=False) for b in rows], "max_items": batches.MAX_ITEMS}


@router.post("/parse")
def parse_list(body: PreviewIn, user: User = Depends(current_user)):
    """Prévia da importação de lista (uma ideia por linha)."""
    items = batches.parse_list(body.import_text)
    return {"items": items[: batches.MAX_ITEMS], "truncated": len(items) > batches.MAX_ITEMS}


@router.post("", status_code=201)
def create_batch(body: batches.BatchIn, user: User = Depends(require_tool("batch")), db: Session = Depends(get_db)):
    b = batches.create(db, user, body)
    db.commit()
    return batches.serialize(db, user, b)


@router.get("/{batch_id}")
def get_batch(batch_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return batches.serialize(db, user, batches.get_owned(db, user.id, batch_id))


@router.patch("/{batch_id}")
def update_batch(batch_id: uuid.UUID, body: batches.BatchPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    b = batches.update(db, user, batches.get_owned(db, user.id, batch_id), body)
    db.commit()
    return batches.serialize(db, user, b)


@router.delete("/{batch_id}", status_code=204)
def delete_batch(batch_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    batches.delete(db, batches.get_owned(db, user.id, batch_id))
    db.commit()


@router.post("/{batch_id}/items")
def add_items(batch_id: uuid.UUID, body: batches.ItemsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    b = batches.get_owned(db, user.id, batch_id)
    batches.add_items(db, user, b, body)
    db.commit()
    return batches.serialize(db, user, b)


@router.delete("/{batch_id}/items/{item_id}")
def remove_item(batch_id: uuid.UUID, item_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    b = batches.get_owned(db, user.id, batch_id)
    batches.remove_item(db, b, item_id)
    db.commit()
    return batches.serialize(db, user, b)


@router.put("/{batch_id}/order")
def reorder(batch_id: uuid.UUID, body: OrderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    b = batches.get_owned(db, user.id, batch_id)
    batches.reorder(db, b, body.ids)
    db.commit()
    return batches.serialize(db, user, b)


@router.get("/{batch_id}/quote")
def quote(batch_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return batches.quote(db, user, batches.get_owned(db, user.id, batch_id))


@router.post("/{batch_id}/start", dependencies=[Depends(limiter("generate"))])
def start(batch_id: uuid.UUID, body: StartIn, user: User = Depends(require_tool("batch")), db: Session = Depends(get_db)):
    b = batches.start(db, user, batches.get_owned(db, user.id, batch_id), body.strategy)
    db.commit()
    batches.advance(db, b.id)
    db.expire_all()
    return batches.serialize(db, user, batches.get_owned(db, user.id, batch_id))


@router.post("/{batch_id}/pause")
def pause(batch_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    b = batches.pause(batches.get_owned(db, user.id, batch_id))
    db.commit()
    return batches.serialize(db, user, b)


@router.post("/{batch_id}/cancel")
def cancel(batch_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    b = batches.cancel(db, batches.get_owned(db, user.id, batch_id))
    db.commit()
    return batches.serialize(db, user, b)


@router.post("/{batch_id}/retry")
def retry(batch_id: uuid.UUID, body: RetryIn, user: User = Depends(require_tool("batch")), db: Session = Depends(get_db)):
    b = batches.get_owned(db, user.id, batch_id)
    batches.retry(db, b, body.item_id)
    db.commit()
    return batches.serialize(db, user, b)
