"""Ciclo de vida dos jobs de geração: criação idempotente + reserva, execução,
captura em sucesso e reembolso automático em falha técnica."""
import logging
import math
import traceback
import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from celery.exceptions import SoftTimeLimitExceeded

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import Conflict, DomainError, ProviderNotConfigured, TechnicalError, UserInputError
from app.models import GenerationJob, User, VideoAsset, VideoProject, VideoScene, utcnow
from app.services import credit_alerts, credits
from app.services.notifications import notify

log = logging.getLogger("jobs")

JOB_LABELS = {
    "clips_import": "Download do vídeo",
    "clips_process": "Processamento de cortes",
    "clips_render": "Render de corte",
    "story_script": "Roteiro da história",
    "story_generate": "Geração da história",
    "story_edit": "Edição da história",
    "yt_idea_analysis": "Análise de vídeo de referência",
    "yt_style_analysis": "Análise de referência de estilo",
    "yt_script": "Roteiro do vídeo",
    "yt_script_tool": "Ferramenta de roteiro",
    "yt_produce": "Produção do vídeo",
    "yt_scene_image": "Regeneração de cena",
    "yt_thumbnail": "Thumbnails",
    "yt_metadata": "Títulos, descrição e tags",
    "yt_auto": "Produção automática do vídeo",
}


def add_log(job: GenerationJob, stage: str, message: str, level: str = "info", **data) -> None:
    entry = {"ts": utcnow().isoformat(), "stage": stage, "level": level, "message": message}
    if data:
        entry["data"] = data
    job.logs = [*(job.logs or []), entry]


def set_stage(db: Session, job: GenerationJob, stage: str, progress: int, message: str | None = None, **data) -> None:
    job.stage = stage
    job.progress = max(0, min(99, progress))
    add_log(job, stage, message or stage, **data)
    db.commit()


def create_job(db: Session, *, user: User, project: VideoProject | None, type_: str, cost: int, params: dict,
               idem_key: str, is_mock: bool = False) -> tuple[GenerationJob, bool]:
    """Cria o job e reserva créditos na MESMA transação. Retorna (job, criado_agora)."""
    if is_mock and get_settings().ENV == "production":
        # Nunca cobrar créditos por conteúdo simulado em produção.
        raise ProviderNotConfigured("Geração indisponível no momento: provedores de IA aguardando configuração")
    key = (idem_key or str(uuid.uuid4()))[:100]
    existing = db.scalar(select(GenerationJob).where(GenerationJob.user_id == user.id, GenerationJob.idempotency_key == key))
    if existing:
        return existing, False
    from app.services import entitlements

    entitlements.check_job(db, user, type_)  # permissão do plano e tolerância de pagamento (backend é a autoridade)
    job = GenerationJob(
        user_id=user.id, project_id=project.id if project else None, type=type_, cost_credits=cost,
        idempotency_key=key, params=params, is_mock=is_mock, logs=[],
    )
    db.add(job)
    try:
        db.flush()
        if cost > 0:
            credits.reserve(db, user_id=user.id, job_id=job.id, amount=cost, description=JOB_LABELS.get(type_, type_))
        add_log(job, "queued", "Job criado" + (f"; {cost} créditos reservados" if cost else ""))
        if project:
            project.status = "processing"
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(GenerationJob).where(GenerationJob.user_id == user.id, GenerationJob.idempotency_key == key))
        if existing:
            return existing, False
        raise
    except Exception:
        db.rollback()
        raise
    return job, True


def assert_project_idle(db: Session, user: User, project: VideoProject, idem_key: str | None, *, types=None,
                        scene_id=None) -> None:
    """Um job pago por vez no projeto (opcionalmente só para certos tipos/cena). Repetição com a mesma
    Idempotency-Key não é bloqueada: create_job devolve o job já existente sem cobrar de novo."""
    key = (idem_key or "")[:100]
    if key and db.scalar(select(GenerationJob.id).where(GenerationJob.user_id == user.id, GenerationJob.idempotency_key == key)):
        return
    db.scalar(select(VideoProject.id).where(VideoProject.id == project.id).with_for_update())  # serializa (PostgreSQL)
    q = select(GenerationJob).where(GenerationJob.project_id == project.id, GenerationJob.status.in_(("queued", "running")))
    for j in db.scalars(q):
        if types and j.type not in types:
            continue
        if scene_id is not None and j.type == "clips_render" and (j.params or {}).get("scene_id") != str(scene_id):
            continue
        raise Conflict("Já existe um processamento em andamento neste projeto. Aguarde a conclusão.", code="project_busy")


def enqueue(job_id) -> None:
    if get_settings().CELERY_TASK_ALWAYS_EAGER:
        run_job(str(job_id))
        return
    from app.workers.tasks import run_job_task

    run_job_task.apply_async(args=[str(job_id)])


def _handlers() -> dict[str, Callable]:
    from app.services import clips, media_import, stories, youtube_ideas, youtube_production, youtube_styles

    return {
        "clips_import": media_import.handle_import,
        "clips_process": clips.handle_process,
        "clips_render": clips.handle_render,
        "story_script": stories.handle_script,
        "story_generate": stories.handle_generate,
        "story_edit": stories.handle_edit,
        "yt_idea_analysis": youtube_ideas.handle_analysis,
        "yt_style_analysis": youtube_styles.handle_analysis,
        "yt_script": youtube_production.handle_script,
        "yt_script_tool": youtube_production.handle_tool,
        "yt_produce": youtube_production.handle_produce,
        "yt_scene_image": youtube_production.handle_scene_image,
        "yt_thumbnail": youtube_production.handle_thumbnail,
        "yt_metadata": youtube_production.handle_metadata,
        "yt_auto": youtube_production.handle_auto,
    }


def _job_link(job: GenerationJob) -> str | None:
    if not job.project_id:
        return None
    if job.type.startswith("yt_"):
        return f"/app/youtube/produzir/{job.project_id}"
    return f"/app/projetos/{job.project_id}"


def _aware(dt):
    from datetime import timezone

    return dt.replace(tzinfo=timezone.utc) if dt is not None and dt.tzinfo is None else dt


OUTPUT_KINDS = ("image", "audio", "scene_video", "render", "manifest", "clip", "transcript", "thumbnail")


def discard_outputs(db: Session, job: GenerationJob) -> int:
    """Falha técnica = reembolso integral: o que o job já tinha gravado (etapas salvas antes da falha) é
    descartado e as cenas voltam ao estado anterior, para que nada pago fique disponível de graça."""
    if not job.project_id or not job.started_at:
        return 0
    jid = str(job.id)
    cand = db.scalars(select(VideoAsset).where(VideoAsset.project_id == job.project_id, VideoAsset.kind.in_(OUTPUT_KINDS),
                                               VideoAsset.created_at >= job.started_at))
    assets = [a for a in cand if jid in a.storage_key or a.kind == "thumbnail" or (a.meta or {}).get("role") == "thumbnail_base"]
    ids = {a.id for a in assets}
    project = db.get(VideoProject, job.project_id)
    for sc in db.scalars(select(VideoScene).where(VideoScene.project_id == job.project_id)):
        meta, dirty = dict(sc.meta or {}), set(sc.dirty or [])
        for field, kinds in (("image_asset_id", ("image",)), ("output_asset_id", ("scene_video", "clip", "manifest")),
                             ("audio_asset_id", ("audio",))):
            if getattr(sc, field) not in ids:
                continue
            prev = db.scalar(select(VideoAsset.id).where(VideoAsset.scene_id == sc.id, VideoAsset.kind.in_(kinds),
                                                         VideoAsset.created_at < job.started_at)
                             .order_by(VideoAsset.created_at.desc()).limit(1))
            setattr(sc, field, prev)
            if field == "image_asset_id" and (prev is None or job.type in ("yt_produce", "yt_auto")):
                dirty.add("scene_image")  # volta a ser pendente (e cobrada) na próxima produção
            if field == "audio_asset_id":
                meta.pop("audio_hash", None)
                meta.pop("tts_key", None)
        if meta.get("anim_job") == jid:
            # animação nova deste job foi descartada: a cena volta à animação anterior (restaurada acima) e à chave dela
            prev_key = meta.pop("anim_key_prev", None)
            meta.pop("anim_job", None)
            if prev_key:
                meta["anim_key"] = prev_key
            else:
                meta.pop("anim_key", None)
        if sc.kind == "clip" and job.type == "clips_process" and sc.created_at and _aware(sc.created_at) >= _aware(job.started_at):
            db.delete(sc)  # cortes criados pelo processamento que falhou não podem ser renderizados de graça
            continue
        if sc.kind == "yt_scene" and dirty != set(sc.dirty or []):
            sc.dirty = sorted(dirty)
        sc.meta = meta
    if project:
        if project.thumbnail_asset_id in ids:
            project.thumbnail_asset_id = None
        s = project.settings or {}
        if s.get("thumbnail_asset_id") and uuid.UUID(str(s["thumbnail_asset_id"])) in ids:
            project.settings = {**s, "thumbnail_asset_id": None}
    if job.output_asset_id in ids:
        job.output_asset_id = None
    from app.providers import registry

    storage = registry.get_storage()
    for a in assets:
        shared = db.scalar(select(VideoAsset.id).where(VideoAsset.storage_key == a.storage_key, VideoAsset.id != a.id).limit(1))
        db.delete(a)
        if shared is None:
            try:
                storage.delete(a.storage_key)
            except Exception:  # noqa: BLE001 - o registro já foi removido; o arquivo órfão não é acessível
                log.warning("Falha ao remover arquivo descartado do job %s", job.id)
    if job.type == "yt_auto" and project:
        # modo automático parte de um projeto sem roteiro: a falha devolve tudo, então o roteiro gerado também sai
        db.execute(delete(VideoScene).where(VideoScene.project_id == project.id, VideoScene.kind == "yt_scene",
                                           VideoScene.created_at >= job.started_at))
        project.script = None
        project.settings = {**(project.settings or {}), "metadata": None}
    if project and not job.type.startswith("yt_") and project.status in ("completed", "ready") and ids:
        still = db.scalar(select(VideoAsset.id).where(VideoAsset.project_id == project.id,
                                                      VideoAsset.kind.in_(("render", "manifest", "clip"))).limit(1))
        if still is None:
            project.status = "failed"
    db.flush()
    if assets:
        add_log(job, "discard", f"{len(assets)} arquivo(s) parciais descartados após a falha técnica")
    return len(assets)


def add_cost(job: GenerationJob, result) -> None:
    """Soma ao job o custo real do provedor: valor informado pelo provedor (cost_cents) + tokens do LLM
    precificados pela tabela do administrador (MODEL_COSTS). Arredonda para cima: margem nunca superestimada."""
    from app.services import cost_engine

    cost = float(getattr(result, "cost_cents", 0) or 0) + cost_engine.llm_cost_cents((result.data or {}).get("usage"))
    if cost > 0:
        job.provider_cost_cents = (job.provider_cost_cents or 0) + math.ceil(cost)


def _reload_keeping_cost(db: Session, job: GenerationJob, jid) -> GenerationJob:
    """Desfaz a transação do job que falhou sem perder o custo já gasto com provedores (o reembolso ao usuário
    não devolve o que foi pago ao fornecedor: o relatório de margem precisa enxergar essa perda)."""
    spent = job.provider_cost_cents or 0
    db.rollback()
    job = db.get(GenerationJob, jid)
    if spent > (job.provider_cost_cents or 0):
        job.provider_cost_cents = spent
    return job


def transition(db: Session, job: GenerationJob, frm: tuple[str, ...], to: str) -> bool:
    """Máquina de estados: muda o status SÓ se o atual (no banco) estiver em `frm`, de forma atômica.
    Duas partes concorrentes (worker x reaper) nunca concluem o mesmo job: a segunda recebe False."""
    db.flush()
    n = db.execute(update(GenerationJob).where(GenerationJob.id == job.id, GenerationJob.status.in_(frm))
                   .values(status=to).execution_options(synchronize_session=False)).rowcount
    if n:
        job.status = to
    return bool(n)


def fail_job(db: Session, job: GenerationJob, *, code: str, message: str, technical: bool,
             expected: tuple[str, ...] = ("running",)) -> bool:
    """Marca falha. Técnica => reembolso 100% (idempotente). Usuário => sem reembolso.
    Só a partir de `expected` (padrão: running): um job já concluído ou já falhado nunca muda de estado."""
    if not transition(db, job, expected, "failed"):
        log.info("Job %s já estava encerrado (%s): falha '%s' ignorada", job.id, job.status, code)
        return False
    job.finished_at = utcnow()
    job.error_code = code
    job.error_message = message[:2000]
    job.failure_kind = "technical" if technical else "user"
    project = db.get(VideoProject, job.project_id) if job.project_id else None
    if project and job.type.startswith("yt_"):
        # Estúdio YouTube: a falha de uma etapa não invalida a produção; volta ao estado anterior
        prev = (job.params or {}).get("prev_status")
        project.status = prev if prev and prev != "processing" else "draft"
    elif project and job.type == "clips_import":
        # importação falha não afeta o projeto: volta ao estado anterior (com ou sem vídeo já enviado)
        project.status = "uploaded" if (project.settings or {}).get("source_asset_id") else "draft"
    elif project:
        project.status = "failed" if project.status == "processing" else project.status
    if job.type == "yt_style_analysis":
        from app.services import youtube_styles

        youtube_styles.mark_failed(db, (job.params or {}).get("style_id"))
    label = JOB_LABELS.get(job.type, job.type)
    if technical:
        try:
            with db.begin_nested():
                discard_outputs(db, job)
        except Exception:  # noqa: BLE001 - o descarte nunca pode impedir o reembolso
            log.exception("Falha ao descartar resultados do job %s", job.id)
        refunded = credits.refund(db, job_id=job.id, reason=f"falha técnica ({code})")
        if refunded:
            job.refund_status = "refunded"
            add_log(job, "refund", f"Reembolso automático de {job.cost_credits} créditos")
        notify(db, job.user_id, "job_failed", f"{label} falhou",
               "Houve uma falha técnica. " + ("Seus créditos foram devolvidos integralmente." if refunded else ""),
               _job_link(job), dedupe_key=f"job_failed:{job.id}")
    else:
        if credits.capture(db, job_id=job.id):
            job.refund_status = "denied"
            credit_alerts.safe_check(db, job.user_id)
        notify(db, job.user_id, "job_failed", f"{label} não concluído", message[:300],
               _job_link(job), dedupe_key=f"job_failed:{job.id}")
    return True


# ---------- heartbeat do job em execução (worker vivo) — detecta queda do worker sem esperar 6 h
JOB_HEARTBEAT_SECONDS = 60
JOB_HEARTBEAT_TTL = 300
JOB_ORPHAN_GRACE = timedelta(minutes=10)  # sem heartbeat depois disso = worker que executava o job morreu
JOB_SOFT_TIME_LIMIT = 6 * 3600 - 15 * 60  # o próprio job encerra (falha técnica com reembolso) antes do reaper de 6 h
JOB_TIME_LIMIT = 6 * 3600


def _hb_key(jid) -> str:
    return f"job:hb:{jid}"


def _redis():
    import redis

    return redis.Redis.from_url(get_settings().REDIS_URL, socket_connect_timeout=2, socket_timeout=5)


def _heartbeats_enabled() -> bool:
    return not get_settings().CELERY_TASK_ALWAYS_EAGER  # modo imediato (dev/testes): o job roda dentro da API


def _start_heartbeat(jid):
    """Grava o heartbeat agora e a cada minuto enquanto o job roda. Falha do Redis só vai para o log."""
    import threading

    if not _heartbeats_enabled():
        return None
    stop = threading.Event()

    def beat():
        try:
            _redis().set(_hb_key(jid), utcnow().isoformat(), ex=JOB_HEARTBEAT_TTL)
        except Exception as e:  # noqa: BLE001
            log.warning("Heartbeat do job %s não gravado: %s", jid, type(e).__name__)

    beat()

    def loop():
        while not stop.wait(JOB_HEARTBEAT_SECONDS):
            beat()

    threading.Thread(target=loop, name=f"job-heartbeat:{jid}", daemon=True).start()
    return stop


def _stop_heartbeat(jid, stop) -> None:
    if stop is None:
        return
    stop.set()
    try:
        _redis().delete(_hb_key(jid))
    except Exception:  # noqa: BLE001 - expira sozinho (TTL)
        pass


def worker_alive(jid) -> bool | None:
    """True/False: há (ou não) worker executando o job. None: não dá para saber (sem heartbeat ou Redis fora)."""
    if not _heartbeats_enabled():
        return None
    try:
        return bool(_redis().exists(_hb_key(jid)))
    except Exception:  # noqa: BLE001 - na dúvida, nunca derruba um job que pode estar vivo
        return None


def fail_if_orphaned(db: Session, job: GenerationJob) -> bool:
    """Job 'running' cujo worker morreu (sem heartbeat após a carência): falha técnica com reembolso integral."""
    if job.status != "running" or not job.started_at or _aware(job.started_at) > utcnow() - JOB_ORPHAN_GRACE:
        return False
    if worker_alive(job.id) is not False:
        return False
    add_log(job, "worker_lost", "O worker que processava o job parou (reinício ou queda)", level="error")
    return fail_job(db, job, code="worker_lost", message="O processamento foi interrompido por uma falha no servidor",
                    technical=True)


def run_job(job_id: str) -> None:
    db = SessionLocal()
    try:
        jid = uuid.UUID(str(job_id))
        claimed = db.execute(
            update(GenerationJob)
            .where(GenerationJob.id == jid, GenerationJob.status == "queued")
            .values(status="running", started_at=utcnow(), stage="starting")
        ).rowcount
        db.commit()
        if not claimed:
            # já executado / em execução: nunca roda (nem cobra) duas vezes. Reentrega após queda do worker:
            # se ninguém mais executa o job (sem heartbeat), ele falha agora com reembolso, sem esperar o reaper.
            job = db.get(GenerationJob, jid)
            if job is not None and fail_if_orphaned(db, job):
                db.commit()
            return
        job = db.get(GenerationJob, jid)
        handler = _handlers()[job.type]
        hb = _start_heartbeat(jid)
        try:
            handler(db, job)
            db.refresh(job)
            if not transition(db, job, ("running",), "succeeded"):
                # E4: o job foi encerrado enquanto rodava (tempo máximo / worker dado como perdido) e já foi
                # reembolsado: o resultado que chegou depois é descartado, nunca entregue sem cobrança.
                job = _reload_keeping_cost(db, job, jid)
                try:
                    with db.begin_nested():
                        discard_outputs(db, job)
                except Exception:  # noqa: BLE001
                    log.exception("Falha ao descartar o resultado tardio do job %s", job.id)
                add_log(job, "late_result", "Resultado chegou depois do encerramento do job e foi descartado", level="warning")
                db.commit()
                return
            final = (job.result or {}).get("final_credits")
            final = int(final) if isinstance(final, (int, float)) and final >= 0 else None
            credits.capture(db, job_id=job.id, final_amount=final)
            if final is not None and final < job.cost_credits:
                add_log(job, "settle", f"Consumo final {final} de {job.cost_credits} reservados; {job.cost_credits - final} devolvidos")
                job.cost_credits = final
            job.progress = 100
            job.stage = "done"
            job.finished_at = utcnow()
            add_log(job, "done", "Concluído")
            if job.type not in ("story_script", "yt_idea_analysis", "yt_style_analysis", "yt_script", "yt_script_tool",
                                "yt_scene_image", "yt_thumbnail", "yt_metadata") and not (job.params or {}).get("batch_item_id"):
                notify(db, job.user_id, "job_succeeded", f"{JOB_LABELS.get(job.type, job.type)} concluído",
                       "Seu conteúdo está pronto.", _job_link(job),
                       dedupe_key=f"job_succeeded:{job.id}")
            credit_alerts.safe_check(db, job.user_id)  # consumo confirmado: avalia alerta de saldo baixo
            db.commit()
        except ProviderNotConfigured as e:  # provedor indisponível não é erro do usuário: reembolso integral
            job = _reload_keeping_cost(db, job, jid)
            add_log(job, job.stage, e.message, level="error")
            fail_job(db, job, code=e.code, message=e.message, technical=True)
            db.commit()
        except UserInputError as e:  # causada pela entrada do usuário: sem reembolso
            job = _reload_keeping_cost(db, job, jid)
            add_log(job, job.stage, e.message, level="error")
            fail_job(db, job, code=e.code, message=e.message, technical=False)
            db.commit()
        except DomainError as e:
            # E5: no meio do job, conflito/registro ausente/serviço externo fora (Conflict, NotFound, saldo...) não é
            # culpa do usuário — a entrada já foi validada ao criar o job: falha técnica com reembolso integral.
            job = _reload_keeping_cost(db, job, jid)
            add_log(job, job.stage, e.message, level="error")
            fail_job(db, job, code=e.code, message=e.message, technical=True)
            db.commit()
        except TechnicalError as e:
            job = _reload_keeping_cost(db, job, jid)
            add_log(job, e.stage or job.stage, e.message, level="error", provider=e.provider)
            fail_job(db, job, code=e.code, message=e.message, technical=True)
            db.commit()
        except SoftTimeLimitExceeded:  # tempo máximo do job: falha técnica com reembolso
            job = _reload_keeping_cost(db, job, jid)
            add_log(job, job.stage, "Job excedeu o tempo máximo", level="error")
            fail_job(db, job, code="timeout", message="Tempo máximo de processamento excedido", technical=True)
            db.commit()
        except Exception as e:  # erro inesperado do sistema = falha técnica
            log.exception("job %s falhou", job_id)
            job = _reload_keeping_cost(db, job, jid)
            add_log(job, job.stage, f"Erro interno: {type(e).__name__}", level="error", trace=traceback.format_exc()[-1500:])
            fail_job(db, job, code="internal_error", message="Erro interno no processamento", technical=True)
            db.commit()
        finally:
            _stop_heartbeat(jid, hb)
    finally:
        db.close()
        _batch_hook(job_id)


def _batch_hook(job_id) -> None:
    """Produções em lote: atualiza o item do lote e libera o próximo (uma falha nunca interrompe os demais)."""
    try:
        from app.services import youtube_batch

        youtube_batch.on_job_finished(job_id)
    except Exception:  # noqa: BLE001 - o lote se recupera pela tarefa periódica
        log.exception("Falha ao atualizar lote após o job %s", job_id)


QUEUED_REENQUEUE_MINUTES = 15   # job na fila sem execução (broker fora do ar / queda após o commit)
QUEUED_GIVE_UP_HOURS = 24


def reap_stale_jobs(max_hours: int = 6) -> int:
    """Jobs presos em execução são marcados como falha técnica (com reembolso). Jobs presos na fila são
    reenfileirados (a reivindicação queued→running impede execução dupla) e, depois de 24 h, reembolsados."""
    db = SessionLocal()
    n = 0
    requeue = []
    try:
        now = utcnow()
        give_up = now - timedelta(hours=QUEUED_GIVE_UP_HOURS)
        for job in db.scalars(select(GenerationJob).where(GenerationJob.status == "queued",
                                                          GenerationJob.created_at < now - timedelta(minutes=QUEUED_REENQUEUE_MINUTES))):
            if _aware(job.created_at) < give_up:
                # só se ainda estiver na fila (transição atômica): um worker pode ter acabado de assumir o job
                if fail_job(db, job, code="queue_timeout", message="O processamento não pôde ser iniciado", technical=True,
                            expected=("queued",)):
                    add_log(job, "timeout", "Job não foi executado a tempo", level="error")
                    n += 1
            else:
                requeue.append(job.id)
        limit = now - timedelta(hours=max_hours)
        for job in list(db.scalars(select(GenerationJob).where(GenerationJob.status == "running"))):
            if _aware(job.started_at) and _aware(job.started_at) < _aware(limit):
                if fail_job(db, job, code="timeout", message="Tempo máximo de processamento excedido", technical=True):
                    add_log(job, "timeout", "Job excedeu o tempo máximo", level="error")
                    n += 1
            elif fail_if_orphaned(db, job):  # worker morreu e a tarefa não foi reentregue
                n += 1
        db.commit()
    finally:
        db.close()
    for jid in requeue:
        try:
            enqueue(jid)
        except Exception:  # noqa: BLE001 - nova tentativa no próximo ciclo
            log.exception("Falha ao reenfileirar job %s", jid)
    return n + len(requeue)
