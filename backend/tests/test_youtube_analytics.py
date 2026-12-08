import uuid
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import YoutubeChannel, YoutubeChannelCredential, YoutubePublication, utcnow
from app.services import youtube as yt
from app.services import youtube_analytics as ya
from tests.conftest import make_user
from tests.test_youtube_channels import FakeFernet

A = "/api/v1/youtube/analytics"
DAILY_COLS = ["day", "views", "estimatedMinutesWatched", "averageViewDuration", "subscribersGained", "subscribersLost", "likes"]
VIDEO_COLS = ["video", "views", "estimatedMinutesWatched", "averageViewDuration", "averageViewPercentage", "likes", "comments",
              "subscribersGained"]


def _report(cols, rows):
    return {"columnHeaders": [{"name": c} for c in cols], "rows": rows}


class FakeGoogle:
    def __init__(self, days=60):
        today = utcnow().date()
        # dia i (0 = hoje) tem 10*(i+1) visualizações; 2 inscritos ganhos e 1 perdido por dia
        self.days = {(today - timedelta(days=i)).isoformat(): 10 * (i + 1) for i in range(days)}
        self.calls, self.fail, self.revenue_forbidden = [], None, False

    def __call__(self, url, params, token):
        self.calls.append((url, dict(params)))
        if self.fail:
            raise self.fail
        if url == ya.REPORTS_URL:
            m, dim = params["metrics"], params.get("dimensions")
            if m == "estimatedRevenue":
                if self.revenue_forbidden:
                    raise ya.Forbidden("forbidden")
                return _report(["day", "estimatedRevenue"], [[d, 1.5] for d in sorted(self.days)])
            if dim == "day" and "filters" in params:
                return _report(["day", "views", "estimatedMinutesWatched", "averageViewDuration"], [[params["startDate"], 7, 3, 25.0]])
            if dim == "elapsedVideoTimeRatio":
                return _report(["elapsedVideoTimeRatio", "audienceWatchRatio", "relativeRetentionPerformance"], [[0.5, 0.6, 0.5], [1.0, 0.3, 0.4]])
            if dim == "day":
                return _report(DAILY_COLS, [[d, v, v * 2, 40.0, 2, 1, 1] for d, v in sorted(self.days.items())])
            if dim == "video":
                return _report(VIDEO_COLS, [["vidA", 500, 900, 61.0, 45.0, 10, 2, 3], ["vidB", 200, 300, 30.0, 33.0, 4, 1, 1]])
        if url == ya.CHANNELS_URL:
            return {"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UUx"}}}]}
        if url == ya.PLAYLIST_ITEMS_URL:
            now = utcnow()
            return {"items": [
                {"snippet": {"title": "Vídeo A", "thumbnails": {"medium": {"url": "https://i.ytimg.com/a.jpg"}}},
                 "contentDetails": {"videoId": "vidA", "videoPublishedAt": (now - timedelta(days=10)).isoformat()}},
                {"snippet": {"title": "Vídeo C"}, "contentDetails": {"videoId": "vidC", "videoPublishedAt": (now - timedelta(days=40)).isoformat()}},
            ]}
        if url == ya.VIDEOS_URL:
            return {"items": [{"id": "vidB", "snippet": {"title": "Vídeo B", "publishedAt": "2026-01-02T10:00:00Z"}}]}
        raise AssertionError(url)


@pytest.fixture
def google(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setattr(s, "GOOGLE_CLIENT_SECRET", "secret")
    monkeypatch.setattr(yt, "_fernet", lambda: FakeFernet())
    f = FakeGoogle()
    monkeypatch.setattr(ya, "_api", f)
    return f


def _channel(user, scopes):
    with SessionLocal() as db:
        ch = YoutubeChannel(user_id=user.id, youtube_channel_id=f"UC{uuid.uuid4().hex[:10]}", title="Canal", status="active", is_default=True,
                            subscriber_count=1500, video_count=42)
        db.add(ch)
        db.flush()
        db.add(YoutubeChannelCredential(channel_id=ch.id, refresh_token_enc=yt.encrypt("r"), access_token_enc=yt.encrypt("tok"),
                                        access_token_expires_at=utcnow() + timedelta(hours=1), scopes=scopes))
        db.commit()
        return ch.id


def test_requires_owner_authorization_and_never_invents_numbers(client, google):
    user, h = make_user()
    assert client.get(A, headers=h).json()["state"] == "no_channel"
    cid = _channel(user, [yt.SCOPE_READONLY])
    r = client.get(A, headers=h).json()
    assert r["state"] == "not_authorized" and r["summary"] is None and r["series"] == []
    assert r["channel"]["subscriber_count"] == 1500  # público (Data API), sem métricas privadas
    assert any(u["metric"] == "analytics" for u in r["unavailable"])
    s = client.post(f"{A}/sync", json={"channel_id": str(cid)}, headers=h).json()
    assert s["analytics_status"] == "not_authorized" and google.calls == []

    a = client.post(f"{A}/authorize", json={"channel_id": str(cid)}, headers=h).json()
    q = parse_qs(urlparse(a["authorization_url"]).query)
    scopes = q["scope"][0].split()
    assert yt.SCOPE_ANALYTICS in scopes and yt.SCOPE_REVENUE not in scopes and yt.SCOPE_UPLOAD not in scopes
    assert yt.state_return(q["state"][0]) == "/app/youtube/analytics"
    a = client.post(f"{A}/authorize", json={"channel_id": str(cid), "revenue": True}, headers=h).json()
    assert yt.SCOPE_REVENUE in parse_qs(urlparse(a["authorization_url"]).query)["scope"][0].split()


def test_sync_and_report_with_real_aggregation(client, google):
    user, h = make_user()
    cid = _channel(user, [yt.SCOPE_READONLY, yt.SCOPE_ANALYTICS])
    r = client.get(A, params={"channel_id": str(cid)}, headers=h).json()
    assert r["state"] == "waiting_sync"
    assert client.post(f"{A}/sync", json={"channel_id": str(cid)}, headers=h).json()["analytics_status"] == "ok"
    assert client.post(f"{A}/sync", json={"channel_id": str(cid)}, headers=h).status_code == 429  # proteção de cota

    with SessionLocal() as db:
        db.add(YoutubePublication(user_id=user.id, channel_id=cid, title="Vídeo A", status="published", youtube_video_id="vidA",
                                  published_at=utcnow() - timedelta(days=10)))
        db.commit()
    r = client.get(A, params={"channel_id": str(cid), "period": "28"}, headers=h).json()
    assert r["state"] == "ok" and len(r["series"]) == 28
    views = sum(10 * (i + 1) for i in range(28))
    s = r["summary"]
    assert s["views"] == views and s["minutes_watched"] == views * 2 and s["subscribers_net"] == 28
    assert s["average_view_duration"] == 120.0 and s["estimated_revenue"] is None
    assert r["previous"]["views"] == sum(10 * (i + 1) for i in range(28, 56))
    assert any(u["metric"] == "estimated_revenue" for u in r["unavailable"])
    assert [v["youtube_video_id"] for v in r["videos"]] == ["vidA", "vidB"]
    assert r["videos"][0]["title"] == "Vídeo A" and r["videos"][1]["title"] == "Vídeo B"
    pubs = r["publications"]
    assert sum(m["total"] for m in pubs["months"]) == 2 and sum(m["clipia"] for m in pubs["months"]) == 1
    assert r["channel"]["analytics_synced_at"] and r["sources"]["analytics"].startswith("YouTube Analytics API")

    # 90 dias: os dias sem linha dentro da janela sincronizada contam como zero, não como estimativa
    r90 = client.get(A, params={"channel_id": str(cid), "period": "90"}, headers=h).json()
    assert r90["summary"]["views"] == sum(10 * (i + 1) for i in range(60)) and r90["series"][0]["views"] == 0
    # período personalizado: sem ranking por vídeo (não há dado agregado para janelas arbitrárias)
    today = utcnow().date()
    rc = client.get(A, params={"channel_id": str(cid), "period": "custom", "start": (today - timedelta(days=5)).isoformat(),
                               "end": today.isoformat()}, headers=h).json()
    assert len(rc["series"]) == 6 and rc["videos"] == [] and rc["videos_note"]
    bad = client.get(A, params={"period": "custom", "start": today.isoformat(), "end": (today - timedelta(days=3)).isoformat()}, headers=h)
    assert bad.status_code == 422


def test_revenue_only_with_financial_scope(client, google):
    user, h = make_user()
    cid = _channel(user, [yt.SCOPE_READONLY, yt.SCOPE_ANALYTICS, yt.SCOPE_REVENUE])
    client.post(f"{A}/sync", json={"channel_id": str(cid)}, headers=h)
    r = client.get(A, params={"channel_id": str(cid), "period": "7"}, headers=h).json()
    assert r["summary"]["estimated_revenue"] == 10.5 and r["channel"]["revenue_available"]

    user2, h2 = make_user()
    cid2 = _channel(user2, [yt.SCOPE_READONLY, yt.SCOPE_ANALYTICS, yt.SCOPE_REVENUE])
    google.revenue_forbidden = True  # canal não monetizado
    client.post(f"{A}/sync", json={"channel_id": str(cid2)}, headers=h2)
    r = client.get(A, params={"channel_id": str(cid2), "period": "7"}, headers=h2).json()
    assert r["summary"]["estimated_revenue"] is None and not r["channel"]["revenue_available"]


def test_errors_isolation_and_video_detail(client, google):
    user, h = make_user()
    _, h2 = make_user()
    cid = _channel(user, [yt.SCOPE_READONLY, yt.SCOPE_ANALYTICS])
    client.post(f"{A}/sync", json={"channel_id": str(cid)}, headers=h)
    assert client.get(A, params={"channel_id": str(cid)}, headers=h2).status_code == 404
    assert client.get(f"{A}/videos/vidA", params={"channel_id": str(cid)}, headers=h2).status_code == 404

    d = client.get(f"{A}/videos/vidA", params={"channel_id": str(cid), "period": "28"}, headers=h).json()
    assert d["video"]["title"] == "Vídeo A" and d["series"][0]["views"] == 7
    assert d["retention"][0] == {"position": 0.5, "watch_ratio": 0.6, "relative": 0.5}
    assert client.get(f"{A}/videos/naoexiste", params={"channel_id": str(cid)}, headers=h).status_code == 404

    # falha de autorização: registra o erro e mantém os dados da última sincronização
    google.fail = yt.GoogleAuthError("unauthorized")
    with SessionLocal() as db:
        ch = db.get(YoutubeChannel, cid)
        ya.sync_channel(db, ch)
        db.commit()
    r = client.get(A, params={"channel_id": str(cid)}, headers=h).json()
    assert r["channel"]["analytics_status"] == "token_expired" and "Reconecte" in r["channel"]["analytics_error"]
    assert r["summary"]["views"] > 0
