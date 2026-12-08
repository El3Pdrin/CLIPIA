import io
import uuid

from PIL import Image

from app.core.db import SessionLocal
from app.models import YoutubeChannel
from tests.conftest import make_user

API = "/api/v1/youtube/templates"


def _channel(user_id, yid):
    with SessionLocal() as db:
        ch = YoutubeChannel(user_id=user_id, youtube_channel_id=yid, title=f"Canal {yid}")
        db.add(ch)
        db.commit()
        return str(ch.id)


def _png():
    buf = io.BytesIO()
    Image.new("RGBA", (64, 32), (150, 63, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def test_catalog_has_styles_and_steps(client):
    _, h = make_user()
    c = client.get(f"{API}/catalog", headers=h).json()
    assert len(c["editing_styles"]) == 18 and [s["key"] for s in c["script_steps"]][0] == "hook"
    assert c["defaults"]["settings"]["language"] == "pt-BR"


def test_crud_validation_and_isolation(client):
    ua, ha = make_user()
    _, hb = make_user()
    body = {"name": "Mistérios", "settings": {"niche": "Astronomia", "editing_style": "aurora", "palette": ["#000000", "#963FFF"],
                                              "duration_seconds": 600, "captions": {"style": "karaoke"}},
            "script_structure": [{"key": "cta", "instructions": "Peça inscrição"}, {"key": "hook", "instructions": "Pergunta forte"}]}
    r = client.post(API, json=body, headers=ha)
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["is_default"] is True and t["settings"]["editing_style"] == "aurora"
    keys = [s["key"] for s in t["script_structure"]]
    assert keys[0] == "hook" and keys[-1] == "cta" and len(keys) == 8
    assert [s for s in t["script_structure"] if s["key"] == "intro"][0]["enabled"] is False
    tid = t["id"]
    for bad in ({"name": "x", "settings": {"editing_style": "inexistente"}}, {"name": "x", "settings": {"palette": ["red"]}},
                {"name": "x", "settings": {"duration_seconds": 1}}, {"name": ""}, {"name": "x", "evil_field": 1, "settings": {"tone": "?"}}):
        assert client.post(API, json=bad, headers=ha).status_code == 422
    p = client.patch(f"{API}/{tid}", json={"name": "Mistérios 2", "settings": {"tone": "misterioso"}}, headers=ha).json()
    assert p["name"] == "Mistérios 2" and p["settings"]["tone"] == "misterioso"
    assert client.get(f"{API}/{tid}", headers=hb).status_code == 404
    assert client.patch(f"{API}/{tid}", json={"name": "y"}, headers=hb).status_code == 404
    assert client.delete(f"{API}/{tid}", headers=hb).status_code == 404
    assert client.get(API, headers=hb).json()["items"] == []
    dup = client.post(f"{API}/{tid}/duplicate", headers=ha).json()
    assert dup["name"].endswith("(cópia)") and dup["is_default"] is False and dup["settings"] == p["settings"]
    assert client.delete(f"{API}/{tid}", headers=ha).status_code == 204
    items = client.get(API, headers=ha).json()["items"]
    assert [i["id"] for i in items] == [dup["id"]] and items[0]["is_default"] is True


def test_channel_association_and_defaults(client):
    ua, ha = make_user()
    ub, hb = make_user()
    c1, c2 = _channel(ua.id, "UCa1"), _channel(ua.id, "UCa2")
    foreign = _channel(ub.id, "UCb1")
    t1 = client.post(API, json={"name": "A", "channel_ids": [c1]}, headers=ha).json()
    t2 = client.post(API, json={"name": "B", "channel_ids": [c1, c2]}, headers=ha).json()
    assert t1["channel_ids"] == [c1] and set(t2["channel_ids"]) == {c1, c2}
    # sem acesso cruzado
    assert client.post(API, json={"name": "X", "channel_ids": [foreign]}, headers=ha).status_code == 404
    assert client.put(f"{API}/{t1['id']}/channels", json={"channel_ids": [foreign]}, headers=ha).status_code == 404
    assert client.post(f"{API}/{t1['id']}/default", json={"channel_id": foreign}, headers=ha).status_code == 404
    # padrão por canal e padrão geral
    d = client.post(f"{API}/{t2['id']}/default", json={"channel_id": c2}, headers=ha).json()
    assert d["default_for_channel_ids"] == [c2]
    g = client.post(f"{API}/{t2['id']}/default", json={}, headers=ha).json()
    assert g["is_default"] is True
    assert client.get(f"{API}/{t1['id']}", headers=ha).json()["is_default"] is False
    assert [i["id"] for i in client.get(API, params={"channel_id": c2}, headers=ha).json()["items"]] == [t2["id"]]
    # desassociar limpa o padrão do canal
    r = client.put(f"{API}/{t2['id']}/channels", json={"channel_ids": [c1]}, headers=ha).json()
    assert r["channel_ids"] == [c1] and r["default_for_channel_ids"] == []
    with SessionLocal() as db:
        assert db.get(YoutubeChannel, uuid.UUID(c2)).default_template_id is None


def test_brand_asset_upload(client):
    _, ha = make_user()
    _, hb = make_user()
    r = client.post(f"{API}/assets", params={"slot": "logo"}, files={"file": ("logo.png", _png(), "image/png")}, headers=ha)
    assert r.status_code == 201, r.text
    aid = r.json()["asset_id"]
    assert r.json()["url"] and r.json()["width"] == 64
    t = client.post(API, json={"name": "Com logo", "identity": {"logo_asset_id": aid, "colors": ["#7628D9"]}}, headers=ha).json()
    assert t["identity"]["logo_url"]
    # outro usuário não pode usar a imagem
    assert client.post(API, json={"name": "x", "identity": {"logo_asset_id": aid}}, headers=hb).status_code == 404
    bad = client.post(f"{API}/assets", params={"slot": "logo"}, files={"file": ("x.png", b"not an image", "image/png")}, headers=ha)
    assert bad.status_code == 422
    assert client.post(f"{API}/assets", params={"slot": "banner"}, files={"file": ("l.png", _png(), "image/png")},
                       headers=ha).status_code == 422
