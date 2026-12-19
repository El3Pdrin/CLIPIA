from tests.conftest import make_user

API = "/api/v1"
FAKE_MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 2048


def test_clips_pipeline(client):
    _, h = make_user(balance=50)
    p = client.post(f"{API}/projects", json={"type": "clips", "title": "Podcast"}, headers=h).json()
    bad = client.post(f"{API}/clips/projects/{p['id']}/upload", files={"file": ("a.exe", b"MZ...", "application/octet-stream")}, headers=h)
    assert bad.status_code == 422
    fake = client.post(f"{API}/clips/projects/{p['id']}/upload", files={"file": ("a.mp4", b"not a video at all" * 10, "video/mp4")}, headers=h)
    assert fake.status_code == 422
    up = client.post(f"{API}/clips/projects/{p['id']}/upload", files={"file": ("ep.mp4", FAKE_MP4, "video/mp4")}, headers=h)
    assert up.status_code == 201, up.text
    opts = {"clip_count": 3, "aspect": "9:16", "min_seconds": 10, "max_seconds": 30}
    q = client.post(f"{API}/clips/projects/{p['id']}/quote", json=opts, headers=h).json()
    # análise 1 min (2) + 3 cortes (6) + legendas ceil(90s/60)=2 min (2) + redimensionamento 16:9→9:16 (3) = teto 13
    assert q["credits"] == 13 and q["credits"] == sum(i["credits"] for i in q["breakdown"])
    job = client.post(f"{API}/clips/projects/{p['id']}/process", json=opts, headers=h).json()
    assert job["status"] == "succeeded", job
    d = client.get(f"{API}/projects/{p['id']}", headers=h).json()
    clips = [s for s in d["scenes"] if s["kind"] == "clip"]
    assert len(clips) == 3 and all(c["output_asset_id"] for c in clips)
    assert d["status"] == "ready"
    url = client.get(f"{API}/files/{clips[0]['output_asset_id']}/url", headers=h).json()
    assert url["is_mock"] is True
    local = url["url"].split("/api/v1")[1]
    assert client.get(f"{API}{local}").status_code == 200
    # editor: custo antes de salvar
    c = clips[0]
    dr = client.patch(f"{API}/clips/clips/{c['id']}", params={"dry_run": True}, json={"caption": "Nova legenda"}, headers=h).json()
    assert dr["credits"] == 0
    dr = client.patch(f"{API}/clips/clips/{c['id']}", params={"dry_run": True},
                      json={"start_seconds": c["start_seconds"], "end_seconds": c["start_seconds"] + 8}, headers=h).json()
    assert dr["credits"] == 1 and "trim" in dr["reprocess"]
    bad = client.patch(f"{API}/clips/clips/{c['id']}", json={"start_seconds": 5, "end_seconds": 6}, headers=h)
    assert bad.status_code == 422
    sv = client.patch(f"{API}/clips/clips/{c['id']}", json={"start_seconds": c["start_seconds"], "end_seconds": c["start_seconds"] + 8}, headers=h)
    assert sv.status_code == 200 and sv.json()["dirty"] == ["trim"]
    r = client.post(f"{API}/clips/clips/{c['id']}/render", headers=h).json()
    assert r["status"] == "succeeded" and r["cost_credits"] == 1
    # consumo final pelos cortes reais (nunca acima do teto de 13); a diferença volta ao saldo
    final = client.get(f"{API}/jobs/{job['id']}", headers=h).json()["result"]["final_credits"]
    assert final <= 13
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == 50 - final - 1


def test_stories_pipeline_with_review_and_edits(client):
    _, h = make_user(balance=100)
    ch = client.post(f"{API}/characters", json={"name": "Nina", "visual_traits": "cabelo roxo"}, headers=h).json()
    p = client.post(f"{API}/projects", json={"type": "stories", "title": "Nova história"}, headers=h).json()
    job = client.post(f"{API}/stories/projects/{p['id']}/script",
                      json={"prompt": "Nina descobre uma cidade flutuante", "duration_seconds": 60, "character_ids": [ch["id"]]}, headers=h).json()
    assert job["status"] == "succeeded", job
    d = client.get(f"{API}/projects/{p['id']}", headers=h).json()
    assert d["status"] == "script_ready" and d["script"]["scenes"]
    assert all(s["character_ids"] == [ch["id"]] for s in d["scenes"])
    # revisão do roteiro (grátis)
    script = d["script"]
    script["scenes"][0]["narration"] = "Narração revisada"
    script["scenes"].append({**script["scenes"][-1], "index": 99, "title": "Extra"})
    r = client.put(f"{API}/stories/projects/{p['id']}/script", json=script, headers=h)
    assert r.status_code == 200 and len(r.json()["scenes"]) == len(script["scenes"])
    bad = client.put(f"{API}/stories/projects/{p['id']}/script", json={"title": "x", "scenes": []}, headers=h)
    assert bad.status_code == 422
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == 100
    # edições antes da geração não são permitidas
    assert client.post(f"{API}/stories/projects/{p['id']}/edits", json={"edit_type": "caption", "dry_run": True}, headers=h).status_code == 422
    g = client.post(f"{API}/stories/projects/{p['id']}/generate", headers=h).json()
    assert g["status"] == "succeeded" and g["cost_credits"] == 30, g
    d = client.get(f"{API}/projects/{p['id']}", headers=h).json()
    assert d["status"] == "completed"
    final = [a for a in d["assets"] if a["kind"] in ("render", "manifest")]
    assert final and final[0]["is_mock"]
    scene = d["scenes"][1]
    q = client.post(f"{API}/stories/projects/{p['id']}/edits", json={"edit_type": "caption", "scene_id": scene["id"], "dry_run": True}, headers=h).json()
    assert q["credits"] == 0
    q = client.post(f"{API}/stories/projects/{p['id']}/edits", json={"edit_type": "scene_image", "scene_id": scene["id"], "dry_run": True}, headers=h).json()
    assert q["credits"] == 5
    q = client.post(f"{API}/stories/projects/{p['id']}/edits", json={"edit_type": "full", "dry_run": True}, headers=h).json()
    assert q["credits"] == 30
    e = client.post(f"{API}/stories/projects/{p['id']}/edits",
                    json={"edit_type": "caption", "scene_id": scene["id"], "payload": {"caption": "Legenda nova"}}, headers=h).json()
    assert e["status"] == "succeeded" and e["cost_credits"] == 0
    e = client.post(f"{API}/stories/projects/{p['id']}/edits",
                    json={"edit_type": "scene_image", "scene_id": scene["id"], "payload": {"visual_prompt": "night city"}}, headers=h).json()
    assert e["status"] == "succeeded" and e["cost_credits"] == 5
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == 100 - 30 - 5
    hist = client.get(f"{API}/jobs", headers=h).json()
    assert hist["total"] == 4
    notes = client.get(f"{API}/notifications", headers=h).json()
    assert notes["unread"] >= 3
    assert client.post(f"{API}/notifications/read-all", headers=h).status_code == 204
    assert client.get(f"{API}/notifications", headers=h).json()["unread"] == 0


def test_provider_not_configured_blocks_without_charge(client, monkeypatch):
    _, h = make_user(balance=100)
    p = client.post(f"{API}/projects", json={"type": "stories", "title": "Nova história"}, headers=h).json()
    client.post(f"{API}/stories/projects/{p['id']}/script", json={"prompt": "Uma história qualquer bem legal"}, headers=h)
    from app.providers import media_ai, registry

    monkeypatch.setattr(registry, "get_image", lambda: media_ai.NoImage())
    r = client.post(f"{API}/stories/projects/{p['id']}/generate", headers=h)
    assert r.status_code == 503 and "aguardando configuração" in r.json()["detail"]
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == 100


def test_system_config(client):
    d = client.get(f"{API}/system/config").json()
    assert d["ai_provider_mode"] == "mock"
    assert d["providers"]["llm"]["mode"] == "mock" and d["providers"]["ffmpeg"]["configured"] is False


def _story(client, h, duration=30):
    p = client.post(f"{API}/projects", json={"type": "stories", "title": "História"}, headers=h).json()
    job = client.post(f"{API}/stories/projects/{p['id']}/script", json={"prompt": "Uma aventura no fundo do mar", "duration_seconds": duration},
                      headers=h).json()
    assert job["status"] == "succeeded", job
    return p["id"], client.get(f"{API}/projects/{p['id']}", headers=h).json()["script"]


def test_story_script_cannot_exceed_purchased_duration_or_change_while_busy(client):
    import uuid
    from app.core.db import SessionLocal
    from app.models import GenerationJob
    u, h = make_user(balance=100)
    pid, script = _story(client, h, 30)
    long = {**script, "scenes": [{**script["scenes"][0], "duration_seconds": 60, "index": i} for i in range(40)]}
    r = client.put(f"{API}/stories/projects/{pid}/script", json=long, headers=h)
    assert r.status_code == 422 and r.json()["code"] == "script_too_long"
    wordy = {**script, "scenes": [{**s, "narration": "x" * 1200} for s in script["scenes"]]}
    r = client.put(f"{API}/stories/projects/{pid}/script", json=wordy, headers=h)
    assert r.status_code == 422 and r.json()["code"] == "narration_too_long"
    assert client.put(f"{API}/stories/projects/{pid}/script", json=script, headers=h).status_code == 200
    with SessionLocal() as db:
        db.add(GenerationJob(user_id=u.id, project_id=uuid.UUID(pid), type="story_generate", status="queued", cost_credits=0,
                             params={}, idempotency_key="busy-test"))
        db.commit()
    assert client.put(f"{API}/stories/projects/{pid}/script", json=script, headers=h).status_code == 409
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == 100


def test_story_full_edit_priced_by_scene_count_and_edits_reuse_voice_and_animation(client, monkeypatch):
    from app.providers import registry
    from app.services import cost_engine
    _, h = make_user(balance=500)
    pid, script = _story(client, h, 60)
    n = len(script["scenes"])
    calls = {"tts": 0, "anim": 0}
    tts, anim = registry.get_tts(), registry.get_animation()
    orig_tts, orig_anim = type(tts).synthesize, type(anim).animate

    def count_tts(self, **kw):
        calls["tts"] += 1
        return orig_tts(self, **kw)

    def count_anim(self, **kw):
        calls["anim"] += 1
        return orig_anim(self, **kw)

    monkeypatch.setattr(type(tts), "synthesize", count_tts)
    monkeypatch.setattr(type(anim), "animate", count_anim)
    body = {**script, "scenes": [{**s, "animate": True} for s in script["scenes"]]}  # "Animar com IA" em todas
    assert client.put(f"{API}/stories/projects/{pid}/script", json=body, headers=h).status_code == 200
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers=h).json()
    assert g["status"] == "succeeded" and calls == {"tts": n, "anim": n}
    scene = client.get(f"{API}/projects/{pid}", headers=h).json()["scenes"][0]
    e = client.post(f"{API}/stories/projects/{pid}/edits",
                    json={"edit_type": "caption", "scene_id": scene["id"], "payload": {"caption": "Nova"}}, headers=h).json()
    assert e["status"] == "succeeded" and calls == {"tts": n, "anim": n}  # legenda: só novo render
    e = client.post(f"{API}/stories/projects/{pid}/edits",
                    json={"edit_type": "scene_image", "scene_id": scene["id"], "payload": {"visual_prompt": "noite"}}, headers=h).json()
    assert e["status"] == "succeeded" and calls == {"tts": n, "anim": n + 1}  # só a cena com imagem nova é animada
    e = client.post(f"{API}/stories/projects/{pid}/edits",
                    json={"edit_type": "text", "scene_id": scene["id"], "payload": {"narration": "Texto novo"}}, headers=h).json()
    assert e["status"] == "succeeded" and calls["tts"] == n + 1  # só a narração alterada é refeita
    # modo variável: edição completa cobra pelo número real de cenas
    monkeypatch.setattr(cost_engine, "story_estimate", lambda *, duration_seconds, scenes, **kw: {"credits": 7 * scenes, "mode": "variable"})
    q = client.post(f"{API}/stories/projects/{pid}/edits", json={"edit_type": "full", "dry_run": True}, headers=h).json()
    secs = sum(max(2, min(10, -(-s["duration_seconds"] // 1))) for s in script["scenes"])
    assert q["credits"] == 7 * n + 6 * secs  # + animação com IA das cenas marcadas


def test_clips_process_uses_quoted_source_and_upload_blocked_while_busy(client):
    import os
    import tempfile
    import uuid
    from app.core.db import SessionLocal
    from app.models import GenerationJob, VideoAsset, VideoProject
    from app.services import clips
    u, h = make_user(balance=100)
    p = client.post(f"{API}/projects", json={"type": "clips", "title": "Podcast"}, headers=h).json()
    first = client.post(f"{API}/clips/projects/{p['id']}/upload", files={"file": ("a.mp4", FAKE_MP4, "video/mp4")}, headers=h).json()
    opts = {"clip_count": 3, "aspect": "9:16", "min_seconds": 10, "max_seconds": 30}
    job = client.post(f"{API}/clips/projects/{p['id']}/process", json=opts, headers=h).json()
    assert job["status"] == "succeeded"
    second = client.post(f"{API}/clips/projects/{p['id']}/upload", files={"file": ("b.mp4", FAKE_MP4, "video/mp4")}, headers=h).json()
    assert second["id"] != first["id"]
    with SessionLocal() as db:
        j = db.get(GenerationJob, uuid.UUID(job["id"]))
        assert j.params["source_asset_id"] == first["id"]
        src, _ = clips._load_inputs(db, j, db.get(VideoProject, uuid.UUID(p["id"])), tempfile.mkdtemp())
        assert str(src.id) == first["id"]  # vídeo enviado depois não substitui o orçado
        db.add(GenerationJob(user_id=u.id, project_id=uuid.UUID(p["id"]), type="clips_process", status="queued", cost_credits=0,
                             params={}, idempotency_key="busy-clips"))
        db.commit()
        n_src = db.query(VideoAsset).filter_by(project_id=uuid.UUID(p["id"]), kind="source").count()
    r = client.post(f"{API}/clips/projects/{p['id']}/upload", files={"file": ("c.mp4", FAKE_MP4, "video/mp4")}, headers=h)
    assert r.status_code == 409 and r.json()["code"] == "project_busy"
    with SessionLocal() as db:
        assert db.query(VideoAsset).filter_by(project_id=uuid.UUID(p["id"]), kind="source").count() == n_src
    assert os.environ.get("ENV") == "test"


def test_paid_jobs_blocked_while_project_busy_and_render_uses_processed_source(client):
    import uuid
    from app.core.db import SessionLocal
    from app.models import GenerationJob
    u, h = make_user(balance=200)
    pid, _ = _story(client, h, 30)
    with SessionLocal() as db:
        db.add(GenerationJob(user_id=u.id, project_id=uuid.UUID(pid), type="story_generate", status="queued", cost_credits=0,
                             params={}, idempotency_key="busy-gen"))
        db.commit()
    r = client.post(f"{API}/stories/projects/{pid}/generate", headers={**h, "Idempotency-Key": "g2"})
    assert r.status_code == 409 and r.json()["code"] == "project_busy"
    r = client.post(f"{API}/stories/projects/{pid}/edits", json={"edit_type": "full"}, headers=h)
    assert r.status_code == 409
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == 200
    # clips: render de um corte usa o vídeo que foi processado, não o último enviado
    p = client.post(f"{API}/projects", json={"type": "clips", "title": "Podcast"}, headers=h).json()
    first = client.post(f"{API}/clips/projects/{p['id']}/upload", files={"file": ("a.mp4", FAKE_MP4, "video/mp4")}, headers=h).json()
    opts = {"clip_count": 3, "aspect": "9:16", "min_seconds": 10, "max_seconds": 30}
    assert client.post(f"{API}/clips/projects/{p['id']}/process", json=opts, headers=h).json()["status"] == "succeeded"
    client.post(f"{API}/clips/projects/{p['id']}/upload", files={"file": ("b.mp4", FAKE_MP4, "video/mp4")}, headers=h)
    clip = [s for s in client.get(f"{API}/projects/{p['id']}", headers=h).json()["scenes"] if s["kind"] == "clip"][0]
    client.patch(f"{API}/clips/clips/{clip['id']}", json={"caption": "Nova"}, headers=h)
    r = client.post(f"{API}/clips/clips/{clip['id']}/render", headers=h).json()
    assert r["status"] == "succeeded"
    with SessionLocal() as db:
        assert db.get(GenerationJob, uuid.UUID(r["id"])).params["source_asset_id"] == first["id"]


def test_reaper_requeues_stuck_queued_jobs_and_refunds_after_24h(client, monkeypatch):
    import uuid
    from datetime import timedelta
    from app.core.db import SessionLocal
    from app.models import GenerationJob, VideoProject, utcnow
    from app.services import credits, jobs
    u, h = make_user(balance=100)
    with SessionLocal() as db:
        proj = VideoProject(user_id=u.id, type="stories", title="t", status="processing")
        db.add(proj)
        db.flush()
        old, recent = uuid.uuid4(), uuid.uuid4()
        for jid, age in ((old, timedelta(hours=25)), (recent, timedelta(minutes=20))):
            db.add(GenerationJob(id=jid, user_id=u.id, project_id=proj.id, type="story_generate", status="queued", cost_credits=10,
                                 params={}, idempotency_key=f"stuck-{jid.hex}", created_at=utcnow() - age))
            db.flush()
            credits.reserve(db, user_id=u.id, job_id=jid, amount=10, description="x")
        db.commit()
    sent = []
    monkeypatch.setattr(jobs, "enqueue", lambda jid: sent.append(jid))
    jobs.reap_stale_jobs()
    with SessionLocal() as db:
        j = db.get(GenerationJob, old)
        assert j.status == "failed" and j.refund_status == "refunded"
        assert db.get(GenerationJob, recent).status == "queued"
    assert sent == [recent]
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == 90
