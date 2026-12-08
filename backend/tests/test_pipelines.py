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
