"""Animação com IA por cena (Vídeo 3D e Estúdio YouTube): preço por segundo animado e segmentos já pagos.

Cada segmento gerado pelo provedor real fica guardado, oculto, junto com a imagem de origem (tipos anim_cache e
anim_cache_img em video_assets) e com o id da tarefa registrado ANTES da espera. Se o job falhar (reembolso integral),
a próxima geração do mesmo conteúdo reaproveita o segmento — ou retoma a tarefa ainda em andamento — sem pagar o
provedor de novo. O segmento usado por um job concluído com sucesso é apagado na limpeza seguinte."""
import hashlib
import json
import logging
import math
import os
import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ProviderError, UserInputError
from app.models import GenerationJob, VideoAsset, utcnow
from app.providers import registry
from app.providers.base import ProviderResult
from app.services import pricing
from app.services.jobs import add_cost, add_log

log = logging.getLogger("animation")

MIN_SECONDS, MAX_SECONDS = 2, 10  # Gen-4 Turbo: duração inteira de 2 a 10 s (o render congela o último quadro)
KIND, IMG_KIND = "anim_cache", "anim_cache_img"
CACHE_KINDS = (KIND, IMG_KIND)
READY_TTL = timedelta(days=7)
PENDING_TTL = timedelta(hours=24)  # a saída da tarefa expira em 24-48 h
RESUMABLE = {"animation_timeout"}


def seconds(duration) -> int:
    """Segundos animados cobrados (e pedidos ao provedor) para uma cena."""
    return max(MIN_SECONDS, min(MAX_SECONDS, math.ceil(float(duration or 5))))


def price(secs: int) -> int:
    return secs * pricing.value("PRICE_ANIMATION_PER_SECOND")


def motion_prompt(visual: str | None) -> str:
    return ("Subtle cinematic camera movement and natural motion of the subjects, faithful to the image. Scene: "
            + (visual or ""))[:1000]


def content_key(*parts) -> str:
    """Identidade do segmento: mesma imagem de origem (ou mesmos dados que a geram), duração, movimento e modelo."""
    anim = registry.get_animation()
    model = get_settings().RUNWAY_VIDEO_MODEL if anim.name == "runway" else anim.name
    return hashlib.sha256(json.dumps([*parts, anim.name, model], default=str).encode()).hexdigest()[:40]


def _uses_cache(anim) -> bool:
    return not anim.is_mock


def _estimate(anim, secs) -> float:
    f = getattr(anim, "estimated_cost_cents", None)
    return float(f(int(secs))) if f else 0.0


def _record(job: GenerationJob, anim, cents: float) -> None:
    if cents > 0:
        add_cost(job, ProviderResult(provider=anim.name, is_mock=False, cost_cents=cents))


def assert_refusal_limit(db: Session, user_id) -> None:
    """Recusas por regras de conteúdo são reembolsadas ao usuário, mas o provedor cobra: depois de várias em 24 h,
    novas gerações com animação ficam bloqueadas ANTES de qualquer cobrança."""
    limit = get_settings().ANIMATION_POLICY_REFUSALS_PER_DAY
    if limit <= 0:
        return
    since = utcnow() - timedelta(hours=24)
    n = db.scalar(select(func.count(GenerationJob.id)).where(
        GenerationJob.user_id == user_id, GenerationJob.error_code == "content_policy", GenerationJob.finished_at >= since))
    if (n or 0) >= limit:
        raise UserInputError("Várias cenas foram recusadas pelas regras de conteúdo nas últimas 24 horas. Revise as "
                             "descrições e tente de novo mais tarde.", code="content_policy_limit")


def _drop(db: Session, rows) -> None:
    storage = registry.get_storage()
    for a in rows:
        if a is None:
            continue
        try:
            storage.delete(a.storage_key)
        except Exception:  # noqa: BLE001 - arquivo órfão inacessível; o registro sai mesmo assim
            log.warning("Falha ao apagar segmento guardado %s", a.id)
        db.delete(a)


def _image_row(db: Session, row: VideoAsset) -> VideoAsset | None:
    iid = (row.meta or {}).get("image_asset_id")
    return db.get(VideoAsset, uuid.UUID(iid)) if iid else None


def cleanup(db: Session, project_id) -> None:
    """Apaga segmentos já entregues (job concluído), vencidos ou órfãos."""
    rows = list(db.scalars(select(VideoAsset).where(VideoAsset.project_id == project_id, VideoAsset.kind.in_(CACHE_KINDS))))
    if not rows:
        return
    now = utcnow()
    used = {r.meta.get("consumed_by") for r in rows if r.kind == KIND and (r.meta or {}).get("consumed_by")}
    done = {str(j) for j in db.scalars(select(GenerationJob.id).where(
        GenerationJob.id.in_([uuid.UUID(u) for u in used]), GenerationJob.status == "succeeded"))} if used else set()
    drop, keep_imgs = [], set()
    for r in rows:
        if r.kind != KIND:
            continue
        m = r.meta or {}
        created = r.created_at if r.created_at.tzinfo else r.created_at.replace(tzinfo=now.tzinfo)
        ttl = PENDING_TTL if m.get("status") != "ready" else READY_TTL
        if m.get("consumed_by") in done or created < now - ttl:
            drop += [r, _image_row(db, r)]
        else:
            keep_imgs.add(m.get("image_asset_id"))
    for r in rows:
        if r.kind == IMG_KIND and str(r.id) not in keep_imgs and r not in drop:
            created = r.created_at if r.created_at.tzinfo else r.created_at.replace(tzinfo=now.tzinfo)
            if created < now - timedelta(hours=1):  # imagem sem segmento (queda entre os dois registros)
                drop.append(r)
    if drop:
        _drop(db, {d.id: d for d in drop if d is not None}.values())
        db.flush()


def purge(batch: int = 200) -> int:
    """Limpeza periódica (tarefa de manutenção): segmentos de projetos que não geram outra animação também saem."""
    from app.core.db import SessionLocal

    n = 0
    with SessionLocal() as db:
        pids = list(db.scalars(select(VideoAsset.project_id).where(VideoAsset.kind.in_(CACHE_KINDS),
                                                                   VideoAsset.project_id.is_not(None))
                               .distinct().limit(batch)))
        for pid in pids:
            try:
                cleanup(db, pid)
                db.commit()
                n += 1
            except Exception:  # noqa: BLE001 - nova tentativa no próximo ciclo
                db.rollback()
                log.exception("Falha ao limpar segmentos guardados do projeto %s", pid)
    return n


def _find(db: Session, project_id, key: str) -> VideoAsset | None:
    for r in db.scalars(select(VideoAsset).where(VideoAsset.project_id == project_id, VideoAsset.kind == KIND)
                        .order_by(VideoAsset.created_at.desc())):
        m = r.meta or {}
        if m.get("key") != key:
            continue
        if m.get("consumed_by"):
            j = db.get(GenerationJob, uuid.UUID(m["consumed_by"]))
            if j is not None and j.status != "failed":
                continue  # entregue (ou em uso) por outro job
        return r
    return None


def reuse(db: Session, job: GenerationJob, sc, key: str, work: str) -> tuple[str, str, ProviderResult | None] | None:
    """Segmento pago numa geração anterior que falhou: (imagem de origem, vídeo, resultado da retomada | None).
    Tarefa ainda sem vídeo baixado é retomada no provedor (sem criar outra)."""
    anim = registry.get_animation()
    if not _uses_cache(anim):
        return None
    cleanup(db, job.project_id)
    row = _find(db, job.project_id, key)
    if row is None:
        return None
    img = _image_row(db, row)
    m = dict(row.meta or {})
    if img is None or (m.get("status") != "ready" and not m.get("task_id")):
        _drop(db, [row, img])  # pedido sem id de tarefa não pode ser retomado
        db.commit()
        return None
    storage = registry.get_storage()
    img_path = os.path.join(work, f"cached_img_{sc.index}.png")
    vid_path = os.path.join(work, f"cached_anim_{sc.index}.mp4")
    resumed = None
    try:
        storage.get_file(img.storage_key, img_path)
        if m.get("status") == "ready":
            storage.get_file(row.storage_key, vid_path)
        else:
            r = anim.resume(task_id=m["task_id"], duration_seconds=m.get("seconds") or MIN_SECONDS, out_path=vid_path)
            if not m.get("cost_recorded"):  # o job que criou a tarefa caiu antes de registrar o custo
                add_cost(job, r)
                resumed = r
            storage.put_file(vid_path, row.storage_key, "video/mp4")
            row.size_bytes = os.path.getsize(vid_path)
            m["status"] = "ready"
    except ProviderError as e:
        if e.code in RESUMABLE:
            db.commit()  # custo e estado preservados; a próxima tentativa retoma de novo
            raise
        add_log(job, "animation", f"Cena {sc.index + 1}: segmento anterior indisponível ({e.code}); gerando outro", level="warning")
        _drop(db, [row, img])
        db.commit()
        return None
    except Exception:  # noqa: BLE001 - arquivo guardado ilegível: gera de novo
        log.exception("Segmento guardado ilegível (%s)", row.id)
        _drop(db, [row, img])
        db.commit()
        return None
    row.meta = {**m, "consumed_by": str(job.id)}
    db.commit()
    add_log(job, "animation", f"Cena {sc.index + 1}: animação reaproveitada de uma geração anterior", reused=True)
    return img_path, vid_path, resumed


def animate(db: Session, job: GenerationJob, sc, *, key: str, image_path: str, secs: int, aspect: str, prompt: str,
            out_path: str) -> ProviderResult:
    """Gera um segmento novo. Com provedor real, a imagem de origem e o id da tarefa ficam guardados antes da espera."""
    anim = registry.get_animation()
    if not _uses_cache(anim):
        return anim.animate(image_path=image_path, duration_seconds=secs, aspect=aspect, out_path=out_path, prompt=prompt)
    storage = registry.get_storage()
    base = f"users/{job.user_id}/projects/{job.project_id}/anim_cache/{key}-{uuid.uuid4().hex[:8]}"
    storage.put_file(image_path, base + ".png", "image/png")
    img = VideoAsset(user_id=job.user_id, project_id=job.project_id, scene_id=sc.id, kind=IMG_KIND, storage_key=base + ".png",
                     content_type="image/png", size_bytes=os.path.getsize(image_path), meta={"key": key})
    db.add(img)
    db.flush()
    row = VideoAsset(user_id=job.user_id, project_id=job.project_id, scene_id=sc.id, kind=KIND, storage_key=base + ".mp4",
                     content_type="video/mp4", size_bytes=0, duration_seconds=secs,
                     meta={"key": key, "status": "pending", "task_id": None, "seconds": secs, "job_id": str(job.id),
                           "image_asset_id": str(img.id), "provider": anim.name})
    db.add(row)
    db.commit()

    def on_task(task_id: str) -> None:
        row.meta = {**row.meta, "task_id": task_id}
        db.commit()

    try:
        r = anim.animate(image_path=image_path, duration_seconds=secs, aspect=aspect, out_path=out_path, prompt=prompt,
                         on_task=on_task)
    except ProviderError as e:
        keep = e.code in RESUMABLE and row.meta.get("task_id")
        # custo de tarefa que a Runway cobra mesmo sem entregar (recusa de segurança, criação sem resposta) ou que
        # segue rodando para ser retomada: entra no job que falhou (o relatório de margem enxerga a perda)
        _record(job, anim, getattr(e, "cost_cents", 0) or (_estimate(anim, secs) if keep else 0))
        if keep:
            row.meta = {**row.meta, "cost_recorded": True}
        else:
            _drop(db, [row, img])
        db.commit()
        raise
    except BaseException:  # queda/tempo máximo do job: com tarefa registrada, a próxima geração retoma
        if row.meta.get("task_id"):
            _record(job, anim, _estimate(anim, secs))
            row.meta = {**row.meta, "cost_recorded": True}
        else:
            _drop(db, [row, img])
        db.commit()
        raise
    add_cost(job, r)
    storage.put_file(out_path, row.storage_key, "video/mp4")
    row.size_bytes = os.path.getsize(out_path)
    row.meta = {**row.meta, "status": "ready", "credits": r.data.get("credits"), "consumed_by": str(job.id)}
    db.commit()
    return r
