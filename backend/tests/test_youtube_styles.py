import io
import uuid

from PIL import Image

from app.core.db import SessionLocal
from app.core.errors import ProviderError
from app.models import CreditWallet, YoutubeStyle
from app.providers import registry
from app.services import youtube_styles as ys
from tests.conftest import make_user

API = "/api/v1/youtube"


def _img(color):
    buf = io.BytesIO()
    Image.new("RGB", (80, 45), color).save(buf, format="PNG")
    return buf.getvalue()


def _upload(client, h, n=2, name="Meu estilo"):
    files = [("files", (f"f{i}.png", _img((20 * i, 40, 200)), "image/png")) for i in range(n)]
    return client.post(f"{API}/styles/custom", files=files, data={"name": name, "notes": "ritmo rápido"}, headers=h)


def test_builtin_library_is_real_production_config(client):
    _, h = make_user()
    d = client.get(f"{API}/styles", headers=h).json()
    assert len(d["builtin"]) == 18 and d["custom"] == []
    keys = {s["key"] for s in d["builtin"]}
    assert {"dinamico", "terminal_ascii", "backrooms", "livro_pop_up"} <= keys
    for s in d["builtin"]:
        c = s["config"]
        assert c["palette"] and c["typography"]["heading"] and c["captions"]["style"] and c["transitions"]
        assert c["pace"]["cuts_per_minute"] > 0 and c["music"]["mood"] and c["composition"] and s["description"]
    # estilos não são cópias com nome trocado
    assert len({str(s["config"]) for s in d["builtin"]}) == 18


def test_apply_builtin_to_template(client):
    _, ha = make_user()
    _, hb = make_user()
    tid = client.post(f"{API}/templates", json={"name": "Canal"}, headers=ha).json()["id"]
    r = client.post(f"{API}/styles/terminal_ascii/apply", json={"template_id": tid}, headers=ha)
    assert r.status_code == 200, r.text
    s = r.json()["settings"]
    assert s["editing_style"] == "terminal_ascii" and s["palette"][1] == "#00FF41" and s["typography"]["heading"] == "JetBrains Mono"
    assert s["transitions"] == "corte_seco" and s["music"]["mood"] == "tensa"
    keep = client.post(f"{API}/styles/aurora/apply", json={"template_id": tid, "merge": False}, headers=ha).json()["settings"]
    assert keep["editing_style"] == "aurora" and keep["palette"][1] == "#00FF41"
    assert client.post(f"{API}/styles/aurora/apply", json={"template_id": tid}, headers=hb).status_code == 404
    assert client.post(f"{API}/styles/inexistente/apply", json={"template_id": tid}, headers=ha).status_code == 404


def test_custom_style_from_reference_analysis_and_apply(client):
    u, h = make_user(balance=50)
    _, hb = make_user()
    r = _upload(client, h)
    assert r.status_code == 201, r.text
    st = r.json()
    assert st["status"] == "pending" and st["config"] is None and len(st["reference"]["frames"]) == 2
    assert st["reference"]["extracted_palette"]
    sid, key = st["id"], st["key"]
    tid = client.post(f"{API}/templates", json={"name": "T"}, headers=h).json()["id"]
    # ainda não analisado: não pode ser usado
    assert client.post(f"{API}/styles/{key}/apply", json={"template_id": tid}, headers=h).status_code == 422
    assert client.patch(f"{API}/templates/{tid}", json={"settings": {"editing_style": key}}, headers=h).status_code == 422
    q = client.get(f"{API}/styles/custom/{sid}/analysis/quote", headers=h).json()
    cost = q["credits"]
    job = client.post(f"{API}/styles/custom/{sid}/analyze", headers={**h, "Idempotency-Key": "st-1"}).json()
    assert job["status"] == "succeeded" and job["type"] == "yt_style_analysis"
    client.post(f"{API}/styles/custom/{sid}/analyze", headers={**h, "Idempotency-Key": "st-1"})
    with SessionLocal() as db:
        assert db.query(CreditWallet).filter_by(user_id=u.id).one().balance == 50 - cost
    ready = client.get(f"{API}/styles/custom/{sid}", headers=h).json()
    assert ready["status"] == "ready" and ready["config"]["palette"] and ready["label"] == "Meu estilo"
    # ajustes validados
    assert client.patch(f"{API}/styles/custom/{sid}", json={"config": {**ready["config"], "transition": "x"}}, headers=h).status_code == 422
    ok = client.patch(f"{API}/styles/custom/{sid}", json={"name": "Neon próprio", "config": {**ready["config"], "palette": ["#112233"]}},
                      headers=h).json()
    assert ok["label"] == "Neon próprio" and ok["config"]["palette"] == ["#112233"]
    t = client.post(f"{API}/styles/{key}/apply", json={"template_id": tid}, headers=h).json()
    assert t["settings"]["editing_style"] == key and t["settings"]["palette"] == ["#112233"]
    # isolamento
    assert client.get(f"{API}/styles/custom/{sid}", headers=hb).status_code == 404
    tb = client.post(f"{API}/templates", json={"name": "B"}, headers=hb).json()["id"]
    assert client.post(f"{API}/styles/{key}/apply", json={"template_id": tb}, headers=hb).status_code == 404
    assert client.post(f"{API}/templates", json={"name": "X", "settings": {"editing_style": key}}, headers=hb).status_code == 404
    # excluir remove o estilo dos moldes
    assert client.delete(f"{API}/styles/custom/{sid}", headers=h).status_code == 204
    assert client.get(f"{API}/templates/{tid}", headers=h).json()["settings"]["editing_style"] is None
    assert client.get(f"{API}/styles", headers=h).json()["custom"] == []


def test_failed_analysis_refunds_and_marks_failed(client, monkeypatch):
    u, h = make_user(balance=50)
    sid = _upload(client, h, n=1).json()["id"]

    def boom(self, **kw):
        raise ProviderError("falha", provider="mock")

    monkeypatch.setattr(type(registry.get_llm()), "analyze_style_reference", boom)
    job = client.post(f"{API}/styles/custom/{sid}/analyze", headers={**h, "Idempotency-Key": "st-f"}).json()
    assert job["status"] == "failed"
    with SessionLocal() as db:
        assert db.query(CreditWallet).filter_by(user_id=u.id).one().balance == 50
        assert db.get(YoutubeStyle, uuid.UUID(sid)).status == "failed"


def test_reference_validation(client, monkeypatch):
    _, h = make_user()
    assert client.post(f"{API}/styles/custom", files=[("files", ("x.png", b"nope", "image/png"))], headers=h).status_code == 422
    assert _upload(client, h, n=ys.FRAMES + 1).status_code == 422
    from app.media import ffmpeg

    monkeypatch.setattr(ffmpeg, "available", lambda: False)
    r = client.post(f"{API}/styles/custom", files=[("files", ("v.mp4", b"\x00" * 100, "video/mp4"))], headers=h)
    assert r.status_code == 503
