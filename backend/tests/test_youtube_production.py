import io
import uuid

from PIL import Image

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import ProviderError
from app.models import CreditWallet, VideoProject, YoutubeChannel, YoutubeIdea
from app.providers import registry
from tests.conftest import make_user

API = "/api/v1/youtube"
P = f"{API}/productions"


def _balance(uid):
    with SessionLocal() as db:
        return db.query(CreditWallet).filter_by(user_id=uid).one().balance


def _price(k):
    return int(getattr(get_settings(), k))


def _png(color=(30, 60, 200), size=(640, 360)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _job(client, url, h, key, body=None):
    r = client.post(url, json=body, headers={**h, "Idempotency-Key": key})
    assert r.status_code == 200, r.text
    return r.json()


def _new(client, h, **kw):
    body = {"theme": "Os mistérios de Marte", "mode": "assisted", "duration_seconds": 60, **kw}
    r = client.post(P, json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_create_uses_template_style_channel_and_idea(client):
    u, h = make_user()
    with SessionLocal() as db:
        ch = YoutubeChannel(user_id=u.id, youtube_channel_id="UCprod", title="Canal")
        idea = YoutubeIdea(user_id=u.id, title="Ideia salva", topic="Buracos negros")
        db.add_all([ch, idea])
        db.commit()
        ch_id, idea_id = str(ch.id), str(idea.id)
    t = client.post(f"{API}/templates", json={"name": "M", "settings": {"tone": "misterioso", "palette": ["#000000", "#FF0000"]}},
                    headers=h).json()
    est = client.get(f"{P}/estimate", params={"duration_seconds": 120}, headers=h).json()
    assert est["credits"] == sum(i["credits"] for i in est["breakdown"]) and len(est["breakdown"]) == 6
    p = _new(client, h, theme="", idea_id=idea_id, channel_id=ch_id, template_id=t["id"], style_key="sci_fi", aspect="9:16")
    assert p["theme"] == "Buracos negros" and p["aspect"] == "9:16" and p["channel_id"] == ch_id
    assert p["brief"]["tone"] == "misterioso" and p["brief"]["editing_style"] == "sci_fi" and p["brief"]["palette"][1] == "#FF0000"
    with SessionLocal() as db:
        assert db.get(YoutubeIdea, uuid.UUID(idea_id)).status == "in_production"
    assert client.post(P, json={"theme": "x"}, headers=h).status_code == 422
    _, hb = make_user()
    assert client.post(P, json={"theme": "Tema", "template_id": t["id"]}, headers=hb).status_code == 404
    assert client.get(f"{P}/{p['id']}", headers=hb).status_code == 404
    assert [i["id"] for i in client.get(P, headers=h).json()["items"]] == [p["id"]]


def test_assisted_flow_script_approval_produce_and_scene_edits(client):
    u, h = make_user(balance=1000)
    p = _new(client, h)
    pid = p["id"]
    assert client.post(f"{P}/{pid}/produce", headers={**h, "Idempotency-Key": "p-1"}).status_code == 422  # sem roteiro
    job = _job(client, f"{P}/{pid}/script", h, "s1")
    assert job["status"] == "succeeded" and job["type"] == "yt_script"
    assert _balance(u.id) == 1000 - _price("PRICE_YT_SCRIPT")
    d = client.get(f"{P}/{pid}", headers=h).json()
    assert d["status"] == "script_ready" and len(d["scenes"]) == 8 and d["script"]["quality"]["checks"]
    assert all(s["dirty"] == ["scene_image"] for s in d["scenes"])
    # modo assistido: produção exige aprovação do roteiro
    r = client.post(f"{P}/{pid}/produce", headers={**h, "Idempotency-Key": "p0"})
    assert r.status_code == 400 and r.json()["code"] == "approval_required"
    client.post(f"{P}/{pid}/approve", json={"step": "script"}, headers=h)
    q = client.get(f"{P}/{pid}/quote", params={"step": "produce"}, headers=h).json()
    expected = 8 * _price("PRICE_YT_IMAGE_SCENE") + _price("PRICE_YT_VOICE_PER_MINUTE") + _price("PRICE_YT_RENDER_PER_MINUTE")  # 60 s = 1 min
    assert q["credits"] == expected
    before = _balance(u.id)
    job = _job(client, f"{P}/{pid}/produce", h, "p1")
    assert job["status"] == "succeeded", job
    assert _balance(u.id) == before - expected
    d = client.get(f"{P}/{pid}", headers=h).json()
    assert d["status"] == "completed" and d["render"]["kind"] == "manifest" and d["needs_render"] is False
    assert all(s["image_url"] for s in d["scenes"])
    # nada mudou: novo render cobra só a montagem
    assert client.get(f"{P}/{pid}/quote", params={"step": "produce"}, headers=h).json()["credits"] == _price("PRICE_YT_RENDER_PER_MINUTE")
    s0, s1 = d["scenes"][0], d["scenes"][1]
    r = client.patch(f"{P}/{pid}/scenes/{s0['id']}", json={"narration": "Nova narração", "transition": "zoom", "duration_seconds": 9},
                     headers=h).json()
    sc = r["scenes"][0]
    assert sc["transition"] == "zoom" and sc["caption"] == "Nova narração" and "render" in sc["dirty"] and r["needs_render"]
    q = client.get(f"{P}/{pid}/quote", params={"step": "produce"}, headers=h).json()
    # só a cena alterada volta para a narração; o vídeo passou de 60 s (61,5 s = 2 min de render)
    assert q["credits"] == _price("PRICE_YT_VOICE_PER_MINUTE") + 2 * _price("PRICE_YT_RENDER_PER_MINUTE")
    assert client.patch(f"{P}/{pid}/scenes/{s0['id']}", json={"transition": "explosao"}, headers=h).status_code == 422
    # reordenar, duplicar, adicionar, excluir
    ids = [s["id"] for s in r["scenes"]]
    r = client.put(f"{P}/{pid}/scenes/order", json={"ids": [ids[1], ids[0], *ids[2:]]}, headers=h).json()
    assert [s["id"] for s in r["scenes"]][:2] == [s1["id"], s0["id"]]
    assert client.put(f"{P}/{pid}/scenes/order", json={"ids": ids[:3]}, headers=h).status_code == 422
    r = client.post(f"{P}/{pid}/scenes/{s0['id']}/duplicate", headers=h).json()
    assert len(r["scenes"]) == 9 and r["scenes"][2]["title"].endswith("(cópia)") and r["scenes"][2]["image_url"]
    r = client.post(f"{P}/{pid}/scenes", json={"after_id": s1["id"]}, headers=h).json()
    assert len(r["scenes"]) == 10 and r["scenes"][1]["title"] == "Nova cena"
    r = client.delete(f"{P}/{pid}/scenes/{r['scenes'][1]['id']}", headers=h).json()
    assert len(r["scenes"]) == 9 and [s["index"] for s in r["scenes"]] == list(range(9))
    # material próprio na cena e regeneração individual
    up = client.post(f"{P}/{pid}/scenes/{s1['id']}/media", files={"file": ("a.png", _png(), "image/png")}, headers=h)
    assert up.status_code == 200 and up.json()["scenes"][0]["media_type"] == "upload"
    assert client.post(f"{P}/{pid}/scenes/{s1['id']}/regenerate", headers={**h, "Idempotency-Key": "rg0"}).status_code == 422
    before = _balance(u.id)
    job = _job(client, f"{P}/{pid}/scenes/{s0['id']}/regenerate", h, "rg1")
    assert job["status"] == "succeeded" and _balance(u.id) == before - _price("PRICE_YT_IMAGE_SCENE")
    assert client.get(f"{P}/{pid}", headers=h).json()["status"] == "completed"


def test_script_tools_edit_and_export_audio_settings(client):
    u, h = make_user(balance=500)
    pid = _new(client, h, mode="custom")["id"]
    assert client.post(f"{P}/{pid}/script/tool", json={"action": "expand"}, headers={**h, "Idempotency-Key": "t0"}).status_code == 422
    _job(client, f"{P}/{pid}/script", h, "s1")
    before = _balance(u.id)
    job = _job(client, f"{P}/{pid}/script/tool", h, "t1", {"action": "grammar", "instruction": ""})
    assert job["status"] == "succeeded" and _balance(u.id) == before - _price("PRICE_YT_SCRIPT_TOOL")
    d = client.get(f"{P}/{pid}", headers=h).json()
    assert "(grammar)" in d["scenes"][0]["narration"]
    assert client.post(f"{P}/{pid}/script/tool", json={"action": "hack"}, headers={**h, "Idempotency-Key": "t2"}).status_code == 422
    e = client.put(f"{P}/{pid}/script", json={"title": "Meu título", "summary": "r", "sections": [{"key": "hook", "text": "Gancho"}]},
                   headers=h).json()
    assert e["title"] == "Meu título" and e["script"]["sections"][0]["text"] == "Gancho"
    # modo personalizado: produz sem aprovação
    assert _job(client, f"{P}/{pid}/produce", h, "p1")["status"] == "succeeded"
    a = client.patch(f"{P}/{pid}/audio", json={"voice": "feminina-suave", "speech_rate": 1.2}, headers=h).json()
    assert a["brief"]["voice"] == "feminina-suave" and a["needs_render"]
    # voz mudou: toda a narração entra no próximo custo
    q = client.get(f"{P}/{pid}/quote", params={"step": "produce"}, headers=h).json()
    assert any("Narração" in i["item"] for i in q["breakdown"])
    x = client.patch(f"{P}/{pid}/export", json={"aspect": "1:1", "height": 720, "fps": 24, "quality": "high"}, headers=h).json()
    assert x["aspect"] == "1:1" and all("scene_image" in s["dirty"] for s in x["scenes"])
    assert client.patch(f"{P}/{pid}/export", json={"aspect": "4:3"}, headers=h).status_code == 422
    v = client.post(f"{P}/{pid}/voice-preview", headers=h).json()
    assert v["available"] is False and v["message"]
    assert client.post(f"{P}/{pid}/music", files={"file": ("m.mp3", b"ID3", "audio/mpeg")}, headers=h).status_code == 503


def test_thumbnails_and_metadata_with_seo(client):
    u, h = make_user(balance=500)
    pid = _new(client, h, mode="custom")["id"]
    _job(client, f"{P}/{pid}/script", h, "s1")
    before = _balance(u.id)
    job = _job(client, f"{P}/{pid}/thumbnails/generate", h, "th1", {"count": 2})
    assert job["status"] == "succeeded" and _balance(u.id) == before - 2 * _price("PRICE_YT_THUMBNAIL")
    d = client.get(f"{P}/{pid}", headers=h).json()
    assert len(d["thumbnails"]) == 2 and sum(t["selected"] for t in d["thumbnails"]) == 1
    up = client.post(f"{P}/{pid}/thumbnails/upload", files={"file": ("t.png", _png(size=(1920, 1080)), "image/png")}, headers=h).json()
    assert len(up["thumbnails"]) == 3 and up["thumbnails"][0]["source"] == "upload"
    tid = up["thumbnails"][0]["id"]
    ed = client.patch(f"{P}/{pid}/thumbnails/{tid}", json={"text": "MARTE ESCONDE ISSO", "text_color": "#FFD400", "position": "superior_direito"},
                      headers=h).json()
    assert len(ed["thumbnails"]) == 3 and ed["thumbnails"][0]["design"]["text"] == "MARTE ESCONDE ISSO"
    sel = client.post(f"{P}/{pid}/thumbnails/{ed['thumbnails'][0]['id']}/select", headers=h).json()
    assert sel["thumbnails"][0]["selected"] and sel["thumbnail_url"]
    # cena sem imagem ainda (não produzida)
    assert client.post(f"{P}/{pid}/thumbnails/from-scene/{d['scenes'][0]['id']}", headers=h).status_code == 422
    before = _balance(u.id)
    job = _job(client, f"{P}/{pid}/metadata", h, "m1")
    assert job["status"] == "succeeded" and _balance(u.id) == before - _price("PRICE_YT_METADATA")
    d = client.get(f"{P}/{pid}", headers=h).json()
    m = d["metadata"]
    assert len(m["titles"]) == 5 and m["selected_title"] == m["titles"][0] and "0:00" in m["description"]
    assert d["seo"]["score"] is not None and d["seo"]["recommendations"] and "não garante" in d["seo"]["disclaimer"]
    old = d["seo"]["score"]
    e = client.patch(f"{P}/{pid}/metadata", json={"links": ["https://exemplo.com/fonte"]}, headers=h).json()
    assert "https://exemplo.com/fonte" in e["metadata"]["description"]
    worse = client.patch(f"{P}/{pid}/metadata", json={"selected_title": "Vídeo novo"}, headers=h).json()
    assert worse["seo"]["score"] < old and any("palavra-chave" in r for r in worse["seo"]["recommendations"])
    assert client.patch(f"{P}/{pid}/metadata", json={"links": ["javascript:alert(1)"]}, headers=h).status_code == 422


def test_automatic_mode_runs_everything_with_confirmed_cost(client):
    u, h = make_user(balance=1000)
    pid = _new(client, h, mode="automatic", duration_seconds=60)["id"]
    q = client.get(f"{P}/{pid}/quote", params={"step": "auto"}, headers=h).json()
    job = _job(client, f"{P}/{pid}/auto", h, "a1")
    assert job["status"] == "succeeded", job
    assert _balance(u.id) == 1000 - q["credits"]
    _job(client, f"{P}/{pid}/auto", h, "a1")  # mesma chave: não cobra de novo
    assert _balance(u.id) == 1000 - q["credits"]
    d = client.get(f"{P}/{pid}", headers=h).json()
    assert d["status"] == "completed" and d["render"] and d["thumbnails"] and d["metadata"]["titles"] and len(d["scenes"]) == 8
    r = client.post(f"{P}/{pid}/auto", headers={**h, "Idempotency-Key": "a2"})
    assert r.status_code == 400 and r.json()["code"] == "auto_done"


def test_failed_step_refunds_and_keeps_production(client, monkeypatch):
    u, h = make_user(balance=100)
    pid = _new(client, h)["id"]

    def boom(self, **kw):
        raise ProviderError("falha", provider="mock")

    monkeypatch.setattr(type(registry.get_llm()), "generate_youtube_script", boom)
    job = _job(client, f"{P}/{pid}/script", h, "f1")
    assert job["status"] == "failed" and _balance(u.id) == 100
    assert client.get(f"{P}/{pid}", headers=h).json()["status"] == "draft"
    _, hb = make_user()
    assert client.delete(f"{P}/{pid}", headers=hb).status_code == 404
    assert client.delete(f"{P}/{pid}", headers=h).status_code == 204
    with SessionLocal() as db:
        assert db.get(VideoProject, uuid.UUID(pid)).deleted_at is not None


def test_upload_scene_without_file_blocks_produce_before_any_charge(client):
    """Cena 'upload' sem arquivo: recusada antes de cobrar/gerar (antes falhava no render e devolvia tudo)."""
    u, h = make_user(balance=1000)
    pid = _new(client, h, mode="automatic")["id"]
    _job(client, f"{P}/{pid}/script", h, "s1")
    d = client.post(f"{P}/{pid}/scenes", json={}, headers=h).json()
    new = d["scenes"][-1]
    assert client.patch(f"{P}/{pid}/scenes/{new['id']}", json={"media_type": "upload"}, headers=h).status_code == 200
    before = _balance(u.id)
    r = client.get(f"{P}/{pid}/quote", params={"step": "produce"}, headers=h)
    assert r.status_code == 422 and r.json()["code"] == "missing_upload"
    r = client.post(f"{P}/{pid}/produce", headers={**h, "Idempotency-Key": "pu"})
    assert r.status_code == 422 and r.json()["code"] == "missing_upload"
    assert _balance(u.id) == before
    d = client.get(f"{P}/{pid}", headers=h).json()
    assert not any(s["image_url"] for s in d["scenes"])  # nada foi gerado


def test_narration_and_render_billed_by_text_not_declared_duration(client):
    u, h = make_user(balance=5000)
    pid = _new(client, h, mode="automatic")["id"]
    _job(client, f"{P}/{pid}/script", h, "s1")
    d = client.get(f"{P}/{pid}", headers=h).json()
    long_text = "palavra " * 250  # 2000 caracteres ≈ 2,4 min de fala
    for s in d["scenes"]:
        client.patch(f"{P}/{pid}/scenes/{s['id']}", json={"duration_seconds": 1, "narration": long_text.strip()}, headers=h)
    q = client.get(f"{P}/{pid}/quote", params={"step": "produce"}, headers=h).json()
    voice = next(i for i in q["breakdown"] if i["item"].startswith("Narração"))
    render = next(i for i in q["breakdown"] if i["item"].startswith("Montagem"))
    n = len(d["scenes"])
    minutes = -(-int(n * len(long_text.strip()) / 14) // 60)
    assert voice["credits"] == _price("PRICE_YT_VOICE_PER_MINUTE") * minutes and minutes > 1
    assert render["credits"] == _price("PRICE_YT_RENDER_PER_MINUTE") * minutes


def test_technical_failure_after_saved_steps_discards_outputs(client, monkeypatch):
    """Falha técnica no render depois de gerar imagens/narração: reembolso integral e nada fica disponível de graça."""
    from app.core.errors import TechnicalError
    from app.models import VideoAsset
    from app.services import youtube_production as yp
    u, h = make_user(balance=1000)
    pid = _new(client, h, mode="automatic")["id"]
    _job(client, f"{P}/{pid}/script", h, "s1")
    quote = client.get(f"{P}/{pid}/quote", params={"step": "produce"}, headers=h).json()["credits"]

    def boom(*a, **kw):
        raise TechnicalError("render caiu", code="render_failed", stage="render")

    monkeypatch.setattr(yp, "_render", boom)
    before = _balance(u.id)
    job = _job(client, f"{P}/{pid}/produce", h, "p-fail")
    assert job["status"] == "failed" and _balance(u.id) == before
    d = client.get(f"{P}/{pid}", headers=h).json()
    assert not any(s["image_url"] for s in d["scenes"])
    assert client.get(f"{P}/{pid}/quote", params={"step": "produce"}, headers=h).json()["credits"] == quote  # tudo pendente de novo
    with SessionLocal() as db:
        assert db.query(VideoAsset).filter(VideoAsset.project_id == uuid.UUID(pid), VideoAsset.kind.in_(("image", "audio"))).count() == 0


def test_provider_unavailable_during_job_is_refunded(client, monkeypatch):
    from app.core.errors import ProviderNotConfigured
    u, h = make_user(balance=100)
    pid = _new(client, h)["id"]

    def gone(self, **kw):
        raise ProviderNotConfigured("LLM aguardando configuração")

    monkeypatch.setattr(type(registry.get_llm()), "generate_youtube_script", gone)
    job = _job(client, f"{P}/{pid}/script", h, "pnc")
    assert job["status"] == "failed" and job["failure_kind"] == "technical" and _balance(u.id) == 100
