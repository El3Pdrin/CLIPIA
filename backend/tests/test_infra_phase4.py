"""FASE 4 (bloco A — infraestrutura): filas e entrega no Celery/Docker, armazenamento em produção, R2, limpeza de
pastas de trabalho e de projetos excluídos, cortes preservados no reprocessamento, legenda por corte, duração mínima,
animação usada no render e custo real dos provedores (inclusive em falhas)."""
import math
import os
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.db import SessionLocal
from app.core.errors import TechnicalError
from app.models import CommunityPost, GenerationJob, VideoAsset, VideoEdit, VideoProject, VideoScene, utcnow
from app.providers import registry
from app.providers.base import ProviderResult
from tests.conftest import make_user
from tests.test_pipelines import FAKE_MP4, _story

API = "/api/v1"
ROOT = Path(__file__).resolve().parents[2]
CLIP_OPTS = {"clip_count": 3, "aspect": "9:16", "min_seconds": 10, "max_seconds": 30}


# ---------------------------------------------------------------- 1. filas e workers
def test_beat_tasks_never_wait_behind_renders_and_expire():
    from app.services.jobs import JOB_TIME_LIMIT
    from app.workers.celery_app import VISIBILITY_TIMEOUT, celery_app

    routes = celery_app.conf.task_routes
    assert routes["jobs.run"]["queue"] == "default"
    for name, entry in celery_app.conf.beat_schedule.items():
        assert routes[entry["task"]]["queue"] in ("maintenance", "billing"), name  # nunca na fila dos renders
        assert 0 < entry["options"]["expires"] < entry["schedule"], name  # rodada atrasada é descartada
    for task in ("youtube.upload", "youtube.batch_advance"):  # publicações agendadas não esperam renders
        assert routes[task]["queue"] == "maintenance"
    assert celery_app.conf.broker_transport_options["visibility_timeout"] == VISIBILITY_TIMEOUT > JOB_TIME_LIMIT
    assert celery_app.conf.worker_max_tasks_per_child


def test_compose_has_a_consumer_for_every_queue_and_safe_worker_shutdown():
    from app.workers.celery_app import celery_app

    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    consumed = set()
    for svc in services.values():
        cmd = svc.get("command") or []
        if "worker" in cmd and "-Q" in cmd:
            consumed |= set(cmd[cmd.index("-Q") + 1].split(","))
    assert {r["queue"] for r in celery_app.conf.task_routes.values()} <= consumed
    worker = services["worker"]
    assert worker["stop_grace_period"] and worker["deploy"]["resources"]["limits"]["memory"]
    assert worker["healthcheck"]["test"] and services["worker-maintenance"]["healthcheck"]["test"]
    assert yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["x-backend"]["environment"][
        "STORAGE_LOCAL_SHARED"] == "true"


# ---------------------------------------------------------------- 2. armazenamento em produção e R2
def test_production_refuses_local_storage_without_shared_volume_and_incomplete_r2():
    base = dict(ENV="production", _env_file=None)
    errs = " ".join(Settings(**base, STORAGE_PROVIDER="local").production_errors())
    assert "STORAGE_LOCAL_SHARED" in errs
    assert "STORAGE_LOCAL_SHARED" not in " ".join(Settings(**base, STORAGE_PROVIDER="local", STORAGE_LOCAL_SHARED=True).production_errors())
    assert "R2_BUCKET" in " ".join(Settings(**base, STORAGE_PROVIDER="r2", R2_ACCOUNT_ID="a").production_errors())
    full = Settings(**base, STORAGE_PROVIDER="r2", R2_ACCOUNT_ID="a", R2_ACCESS_KEY_ID="b", R2_SECRET_ACCESS_KEY="c", R2_BUCKET="d")
    assert not any("R2" in e or "STORAGE" in e for e in full.production_errors())


@pytest.fixture
def r2(monkeypatch):
    from app.providers import storage

    s = get_settings()
    for k, v in (("R2_ACCOUNT_ID", "conta123"), ("R2_ACCESS_KEY_ID", "AKIDTESTE"), ("R2_SECRET_ACCESS_KEY", "segredo-teste"),
                 ("R2_BUCKET", "clipia-teste")):
        monkeypatch.setattr(s, k, v)
    return storage.R2Storage()


def test_r2_storage_uses_bucket_and_safe_keys(r2, monkeypatch):
    import boto3

    calls = []

    class Fake:
        def upload_file(self, *a, **k):
            calls.append(("put", a, k))

        def download_file(self, *a):
            calls.append(("get", a))

        def delete_object(self, **k):
            calls.append(("del", k))

    made = []
    monkeypatch.setattr(boto3, "client", lambda *a, **k: made.append(k) or Fake())
    r2.put_file("/tmp/x.mp4", "users/u/p/a.mp4", "video/mp4")
    r2.get_file("users/u/p/a.mp4", "/tmp/y.mp4")
    r2.delete("users/u/p/a.mp4")
    assert calls[0] == ("put", ("/tmp/x.mp4", "clipia-teste", "users/u/p/a.mp4"), {"ExtraArgs": {"ContentType": "video/mp4"}})
    assert calls[1] == ("get", ("clipia-teste", "users/u/p/a.mp4", "/tmp/y.mp4"))
    assert calls[2] == ("del", {"Bucket": "clipia-teste", "Key": "users/u/p/a.mp4"})
    assert made[0]["endpoint_url"] == "https://conta123.r2.cloudflarestorage.com" and made[0]["region_name"] == "auto"
    with pytest.raises(Exception):
        r2.put_file("/tmp/x.mp4", "../../etc/passwd", "text/plain")


def test_r2_presigned_url_is_signed_offline_for_the_object(r2):
    url = r2.signed_url("users/u/p/clip.mp4", 600)  # assinatura local (botocore), sem rede
    assert url.startswith("https://conta123.r2.cloudflarestorage.com/clipia-teste/users/u/p/clip.mp4?")
    assert "X-Amz-Expires=600" in url and "X-Amz-Signature=" in url and "segredo-teste" not in url


def test_r2_not_configured_fails_clearly(monkeypatch):
    from app.core.errors import ProviderNotConfigured
    from app.providers import storage

    monkeypatch.setattr(get_settings(), "R2_BUCKET", None)
    with pytest.raises(ProviderNotConfigured):
        storage.R2Storage().put_file("/tmp/x", "a/b", "video/mp4")


# ---------------------------------------------------------------- 3. limpeza
def _job(user, status, **kw):
    with SessionLocal() as db:
        j = GenerationJob(user_id=user.id, type="clips_process", status=status, idempotency_key=uuid.uuid4().hex, **kw)
        db.add(j)
        db.commit()
        return j.id


def test_cleanup_work_dirs_removes_only_stale_dirs_of_finished_jobs(tmp_path, monkeypatch):
    from app.services import maintenance

    monkeypatch.setattr(get_settings(), "WORK_DIR", str(tmp_path))
    u, _ = make_user()
    running, done, recent = _job(u, "running"), _job(u, "succeeded"), _job(u, "failed")
    old = time.time() - 3 * 3600
    dirs = {}
    for name in (str(running), f"yt-{done}", str(recent), str(uuid.uuid4()), "nao-e-job"):
        d = tmp_path / name
        (d / "sub").mkdir(parents=True)
        (d / "sub" / "f.bin").write_bytes(b"x")
        dirs[name] = d
        if name != str(recent):
            os.utime(d, (old, old))
    (tmp_path / "celerybeat-schedule").write_text("beat")
    assert maintenance.cleanup_work_dirs() == 2  # job concluído + job desconhecido
    assert dirs[str(running)].exists() and dirs[str(recent)].exists() and dirs["nao-e-job"].exists()
    assert not dirs[f"yt-{done}"].exists() and (tmp_path / "celerybeat-schedule").exists()


def _asset(db, user, project, key, kind="render"):
    a = VideoAsset(user_id=user.id, project_id=project.id, kind=kind, storage_key=key, content_type="video/mp4", size_bytes=1)
    db.add(a)
    db.flush()
    return a


def test_purge_deleted_projects_keeps_published_and_shared_files():
    from app.services import maintenance

    storage = registry.get_storage()
    u, _ = make_user()
    keys = {n: f"users/{u.id}/purge/{n}-{uuid.uuid4().hex}.mp4" for n in ("plain", "posted", "shared", "recent")}
    for k in keys.values():
        p = storage.path(k)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"video")
    with SessionLocal() as db:
        old = VideoProject(user_id=u.id, type="stories", title="Velho", status="completed", settings={},
                           deleted_at=utcnow() - timedelta(days=10))
        new = VideoProject(user_id=u.id, type="stories", title="Recente", status="completed", settings={},
                           deleted_at=utcnow() - timedelta(days=2))
        live = VideoProject(user_id=u.id, type="clips", title="Ativo", status="ready", settings={})
        db.add_all([old, new, live])
        db.flush()
        plain = _asset(db, u, old, keys["plain"])
        posted = _asset(db, u, old, keys["posted"])
        shared = _asset(db, u, old, keys["shared"])
        _asset(db, u, live, keys["shared"], kind="source")  # mesmo arquivo usado por um projeto ativo
        recent = _asset(db, u, new, keys["recent"])
        db.add(CommunityPost(user_id=u.id, project_id=old.id, asset_id=posted.id, kind="stories", title="Publicado"))
        db.commit()
        ids = {n: a.id for n, a in (("plain", plain), ("posted", posted), ("shared", shared), ("recent", recent))}
    assert maintenance.purge_deleted_projects() == 2
    with SessionLocal() as db:
        assert db.get(VideoAsset, ids["plain"]) is None and db.get(VideoAsset, ids["shared"]) is None
        assert db.get(VideoAsset, ids["posted"]) and db.get(VideoAsset, ids["recent"])
    assert not storage.path(keys["plain"]).exists()
    assert storage.path(keys["shared"]).exists() and storage.path(keys["posted"]).exists() and storage.path(keys["recent"]).exists()
    assert maintenance.purge_deleted_projects() == 0  # idempotente


# ---------------------------------------------------------------- 4. AI Clips
def _clips_project(client, h):
    p = client.post(f"{API}/projects", json={"type": "clips", "title": "Podcast"}, headers=h).json()
    up = client.post(f"{API}/clips/projects/{p['id']}/upload", files={"file": ("ep.mp4", FAKE_MP4, "video/mp4")}, headers=h)
    assert up.status_code == 201, up.text
    return p["id"]


def _clips(client, h, pid):
    return sorted((s for s in client.get(f"{API}/projects/{pid}", headers=h).json()["scenes"] if s["kind"] == "clip"),
                  key=lambda s: s["index"])


def test_failed_reprocess_keeps_previous_paid_clips(client, monkeypatch):
    from app.services import clips

    _, h = make_user(balance=200)
    pid = _clips_project(client, h)
    assert client.post(f"{API}/clips/projects/{pid}/process", json=CLIP_OPTS, headers=h).json()["status"] == "succeeded"
    before = _clips(client, h, pid)
    bal = client.get(f"{API}/credits/wallet", headers=h).json()["balance"]

    def boom(*a, **k):
        raise TechnicalError("falha no render", code="render_failed", stage="render")

    monkeypatch.setattr(clips, "_render_one", boom)
    job = client.post(f"{API}/clips/projects/{pid}/process", json=CLIP_OPTS, headers=h).json()
    assert job["status"] == "failed"
    after = _clips(client, h, pid)
    assert [c["id"] for c in after] == [c["id"] for c in before] and all(c["output_asset_id"] for c in after)
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == bal  # reembolso integral


def test_successful_reprocess_replaces_clips_and_removes_old_files(client):
    _, h = make_user(balance=200)
    pid = _clips_project(client, h)
    client.post(f"{API}/clips/projects/{pid}/process", json=CLIP_OPTS, headers=h)
    before = _clips(client, h, pid)
    with SessionLocal() as db:
        old_keys = [db.get(VideoAsset, uuid.UUID(c["output_asset_id"])).storage_key for c in before]
    job = client.post(f"{API}/clips/projects/{pid}/process", json={**CLIP_OPTS, "clip_count": 2}, headers=h).json()
    assert job["status"] == "succeeded", job
    after = _clips(client, h, pid)
    assert len(after) == 2 and [c["index"] for c in after] == [0, 1]
    assert not {c["id"] for c in after} & {c["id"] for c in before}
    storage = registry.get_storage()
    with SessionLocal() as db:
        assert not db.scalars(select(VideoAsset).where(VideoAsset.storage_key.in_(old_keys))).all()
    assert not any(storage.path(k).exists() for k in old_keys)  # apagados depois do commit


def test_moments_shorter_than_min_seconds_are_discarded(client, monkeypatch):
    llm = registry.get_llm()

    def moments(self, **kw):
        return ProviderResult(provider="mock", is_mock=True, data={"moments": [
            {"start": 0, "end": 5, "title": "curto", "score": 99}, {"start": 10, "end": 25, "title": "ok", "score": 80}]})

    monkeypatch.setattr(type(llm), "detect_moments", moments)
    _, h = make_user(balance=200)
    pid = _clips_project(client, h)
    assert client.post(f"{API}/clips/projects/{pid}/process", json=CLIP_OPTS, headers=h).json()["status"] == "succeeded"
    got = _clips(client, h, pid)
    assert [(c["start_seconds"], c["end_seconds"]) for c in got] == [(10, 25)]


def test_custom_caption_applies_only_to_the_edited_clip(client):
    from app.services import clips

    _, h = make_user(balance=200)
    pid = _clips_project(client, h)
    client.post(f"{API}/clips/projects/{pid}/process", json=CLIP_OPTS, headers=h)
    a, b = _clips(client, h, pid)[:2]
    assert client.patch(f"{API}/clips/clips/{a['id']}", json={"caption": "Minha legenda"}, headers=h).status_code == 200
    with SessionLocal() as db:
        sa, sb = db.get(VideoScene, uuid.UUID(a["id"])), db.get(VideoScene, uuid.UUID(b["id"]))
        assert clips._custom_caption(db, sa) is True and clips._custom_caption(db, sb) is False
        sa.meta = {}  # corte editado antes da marcação por corte: o histórico de edições decide
        db.flush()
        assert clips._custom_caption(db, sa) is True
        assert db.scalar(select(VideoEdit.id).where(VideoEdit.scene_id == sb.id)) is None


# ---------------------------------------------------------------- 5. AI Video 3D: animação usada no render
def test_story_animation_is_stored_reused_and_rendered(client, monkeypatch, tmp_path):
    from app.media import ffmpeg

    anim = registry.get_animation()
    count = {"n": 0}

    def animate(self, *, image_path, duration_seconds, aspect, out_path, **kw):
        count["n"] += 1
        Path(out_path).write_bytes(b"\x00\x00\x00\x18ftypmp42anim")
        return ProviderResult(provider="anim-teste", is_mock=True, cost_cents=3)

    monkeypatch.setattr(type(anim), "animate", animate)
    _, h = make_user(balance=500)
    pid, script = _story(client, h, 30)
    n = len(script["scenes"])
    # "Animar com IA" marcado em todas as cenas (adicional por segundo animado)
    body = {**script, "scenes": [{**s, "animate": True} for s in script["scenes"]]}
    assert client.put(f"{API}/stories/projects/{pid}/script", json=body, headers=h).status_code == 200
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers=h).json()
    secs = sum(max(2, min(10, math.ceil(s["duration_seconds"]))) for s in script["scenes"])
    assert g["status"] == "succeeded" and count["n"] == n
    assert g["cost_credits"] == 18 + 6 * secs
    scenes = [s for s in client.get(f"{API}/projects/{pid}", headers=h).json()["scenes"] if s["kind"] != "clip"]
    with SessionLocal() as db:
        vids = [db.get(VideoAsset, uuid.UUID(s["output_asset_id"])) for s in scenes]
        assert all(v and v.kind == "scene_video" for v in vids)
        assert db.get(GenerationJob, uuid.UUID(g["id"])).provider_cost_cents == 3 * n  # custo da animação no job
    e = client.post(f"{API}/stories/projects/{pid}/edits",
                    json={"edit_type": "caption", "scene_id": scenes[0]["id"], "payload": {"caption": "Nova"}}, headers=h).json()
    assert e["status"] == "succeeded" and count["n"] == n  # animação já paga é reaproveitada
    # o render usa o vídeo da animação (sem zoom na imagem) e mantém a narração como trilha de áudio
    runs = []
    monkeypatch.setattr(ffmpeg, "_run", lambda args, **k: runs.append(args))
    ffmpeg.render_story([{"image": "img.png", "video": "anim.mp4", "duration": 5, "caption": None, "audio": "voz.mp3"},
                         {"image": "img2.png", "video": None, "duration": 5, "caption": None, "audio": None}],
                        "out.mp4", "9:16", str(tmp_path))
    first, second = runs[0], runs[1]
    assert "-stream_loop" not in first and first[first.index("-i") + 1] == "anim.mp4"
    assert "tpad=stop_mode=clone" in first[first.index("-vf") + 1] and "zoompan" not in first[first.index("-vf") + 1]
    assert first[first.index("-map") + 1] == "0:v:0" and "1:a:0" in first
    assert "img2.png" in second and "zoompan" in second[second.index("-vf") + 1]


# ---------------------------------------------------------------- 6. custo real
def _model_costs(client, admin, **llm):
    _, hadm = admin
    r = client.put(f"{API}/admin/pricing", json={"model_costs": [
        {"id": "claude-opus", "provider": "anthropic", "model": "claude-opus-5-5", **llm}], "reason": "Tabela do fornecedor"},
        headers=hadm)
    assert r.status_code == 200, r.text
    from app.services import pricing

    pricing.invalidate()


def test_llm_cost_uses_admin_price_table(client, admin):
    from app.services import cost_engine

    usage = {"model": "claude-opus-5-5", "input_tokens": 200_000, "output_tokens": 10_000}
    assert cost_engine.llm_cost_cents(usage) == 0  # sem preço cadastrado: pendente, nunca inventado
    _model_costs(client, admin, input_mtok_cents=1000, output_mtok_cents=5000)
    assert cost_engine.llm_cost_cents(usage) == pytest.approx(200 + 50)
    assert cost_engine.llm_cost_cents({**usage, "model": "claude-opus-5-5-20261201"}) == pytest.approx(250)  # versão datada
    assert cost_engine.llm_cost_cents({**usage, "model": "outro-modelo"}) == 0


def test_failed_job_keeps_provider_cost_and_report_shows_the_loss(client, admin, monkeypatch):
    from app.services import clips

    _model_costs(client, admin, input_mtok_cents=1000, output_mtok_cents=5000)
    llm = registry.get_llm()
    orig = type(llm).detect_moments

    def with_usage(self, **kw):
        r = orig(self, **kw)
        r.data["usage"] = {"model": "claude-opus-5-5", "input_tokens": 100_000, "output_tokens": 1_000}
        return r

    monkeypatch.setattr(type(llm), "detect_moments", with_usage)

    def boom(*a, **k):
        raise TechnicalError("falha no render", code="render_failed", stage="render")

    monkeypatch.setattr(clips, "_render_one", boom)
    _, h = make_user(balance=200)
    pid = _clips_project(client, h)
    job = client.post(f"{API}/clips/projects/{pid}/process", json=CLIP_OPTS, headers=h).json()
    assert job["status"] == "failed" and job["refund_status"] == "refunded"
    with SessionLocal() as db:
        j = db.get(GenerationJob, uuid.UUID(job["id"]))
        assert j.provider_cost_cents == 105  # 100k × 1000 + 1k × 5000 por milhão = 105 ¢, preservado após o rollback
        j.is_mock = False  # o relatório considera só jobs reais
        db.commit()
    _, hadm = admin
    ops = {o["type"]: o for o in client.get(f"{API}/admin/finance", headers=hadm).json()["operations"]}
    row = ops["clips_process"]
    assert row["failed_cost_cents"] >= 105 and row["provider_cost_cents"] >= 105 and row["margin_percent"] is not None
