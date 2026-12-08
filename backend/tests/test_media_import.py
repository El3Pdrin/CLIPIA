import httpx
import pytest

from app.core.errors import UserInputError
from app.services import media_import
from tests.conftest import make_user

API = "/api/v1"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def fake_meta(ref):
        return {"platform": ref.platform, "video_id": ref.video_id, "url": ref.url, "title": "Live de ontem", "author": "Canal",
                "thumbnail_url": None, "duration_seconds": None, "verified": True}

    monkeypatch.setattr(media_import, "fetch_metadata", fake_meta)


@pytest.mark.parametrize("url,platform,vid", [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10s", "youtube", "dQw4w9WgXcQ"),
    ("youtu.be/dQw4w9WgXcQ", "youtube", "dQw4w9WgXcQ"),
    ("https://youtube.com/shorts/dQw4w9WgXcQ", "youtube", "dQw4w9WgXcQ"),
    ("https://m.youtube.com/live/dQw4w9WgXcQ?feature=share", "youtube", "dQw4w9WgXcQ"),
    ("https://clips.twitch.tv/FunnyClipSlug-abc123", "twitch", "FunnyClipSlug-abc123"),
    ("https://www.twitch.tv/canal/clip/FunnyClipSlug-abc123?filter=clips", "twitch", "FunnyClipSlug-abc123"),
])
def test_parse_valid_urls(url, platform, vid):
    ref = media_import.parse_url(url, expected=platform)
    assert ref.platform == platform and ref.video_id == vid


@pytest.mark.parametrize("url,platform,code", [
    ("https://www.youtube.com/playlist?list=PL123", "youtube", "import_unsupported"),
    ("https://www.youtube.com/@canal", "youtube", "import_unsupported"),
    ("https://www.youtube.com/watch?v=curto", "youtube", "invalid_url"),
    ("https://www.twitch.tv/videos/123456789", "twitch", "import_unsupported"),
    ("https://www.twitch.tv/canal", "twitch", "import_unsupported"),
    ("https://vimeo.com/123", "youtube", "import_unsupported"),
    ("https://clips.twitch.tv/FunnyClipSlug", "youtube", "platform_mismatch"),
    ("", "youtube", "invalid_url"),
])
def test_parse_rejects_with_reason(url, platform, code):
    with pytest.raises(UserInputError) as e:
        media_import.parse_url(url, expected=platform)
    assert e.value.code == code and e.value.message


def test_youtube_private_video_reported(monkeypatch):
    monkeypatch.undo()  # usa o fetch_metadata real com transporte simulado (sem rede)
    real_client = httpx.Client
    monkeypatch.setattr(media_import.httpx, "Client",
                        lambda **kw: real_client(transport=httpx.MockTransport(lambda r: httpx.Response(401)), **kw))
    with pytest.raises(UserInputError) as e:
        media_import.fetch_metadata(media_import.parse_url("https://youtu.be/dQw4w9WgXcQ"))
    assert "privado" in e.value.message


def test_import_flow_is_free_and_feeds_clips_pipeline(client):
    _, h = make_user(balance=50)
    p = client.post(f"{API}/projects", json={"type": "clips", "title": "Cortes da Live de GTA RP"}, headers=h).json()
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    chk = client.post(f"{API}/clips/projects/{p['id']}/import/check", json={"url": url, "platform": "youtube"}, headers=h)
    assert chk.status_code == 200 and chk.json()["title"] == "Live de ontem"
    # direitos precisam ser confirmados
    assert client.post(f"{API}/clips/projects/{p['id']}/import", json={"url": url, "platform": "youtube", "rights_confirmed": False},
                       headers=h).status_code == 422
    job = client.post(f"{API}/clips/projects/{p['id']}/import", json={"url": url, "platform": "youtube", "rights_confirmed": True},
                      headers=h).json()
    assert job["status"] == "succeeded" and job["type"] == "clips_import" and job["cost_credits"] == 0
    d = client.get(f"{API}/projects/{p['id']}", headers=h).json()
    src = [a for a in d["assets"] if a["kind"] == "source"]
    assert len(src) == 1 and d["status"] == "uploaded" and d["title"] == "Cortes da Live de GTA RP"
    assert client.get(f"{API}/credits/wallet", headers=h).json()["balance"] == 50
    assert client.get(f"{API}/users/me/stats", headers=h).json()["clips_generated"] == 0
    # segue o fluxo normal de cortes
    opts = {"clip_count": 2, "aspect": "9:16", "min_seconds": 10, "max_seconds": 30}
    done = client.post(f"{API}/clips/projects/{p['id']}/process", json=opts, headers=h).json()
    assert done["status"] == "succeeded"
    assert client.get(f"{API}/users/me/stats", headers=h).json()["clips_generated"] == 2


def test_failed_import_creates_nothing(client, monkeypatch):
    from app.providers import media_import as prov

    def boom(self, *a, **kw):
        raise UserInputError("Este vídeo é privado.", code="import_unavailable")

    monkeypatch.setattr(prov.MockImporter, "download", boom)
    _, h = make_user()
    p = client.post(f"{API}/projects", json={"type": "clips", "title": "Twitch"}, headers=h).json()
    job = client.post(f"{API}/clips/projects/{p['id']}/import",
                      json={"url": "https://clips.twitch.tv/SomeClip-xyz", "platform": "twitch", "rights_confirmed": True}, headers=h).json()
    assert job["status"] == "failed" and job["error_message"] == "Este vídeo é privado."
    d = client.get(f"{API}/projects/{p['id']}", headers=h).json()
    assert not [a for a in d["assets"] if a["kind"] == "source"] and d["status"] == "draft"


def test_import_isolation_and_unconfigured(client, monkeypatch):
    _, ha = make_user()
    _, hb = make_user()
    p = client.post(f"{API}/projects", json={"type": "clips", "title": "A"}, headers=ha).json()
    body = {"url": "https://youtu.be/dQw4w9WgXcQ", "platform": "youtube", "rights_confirmed": True}
    assert client.post(f"{API}/clips/projects/{p['id']}/import", json=body, headers=hb).status_code == 404
    from app.providers import media_import as prov, registry

    monkeypatch.setattr(registry, "get_media_import", lambda: prov.NoImporter())
    r = client.post(f"{API}/clips/projects/{p['id']}/import", json=body, headers=ha)
    assert r.status_code == 503
