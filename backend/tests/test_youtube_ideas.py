from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import CreditWallet, YoutubeIdea
from app.services import youtube_ideas as yi
from tests.conftest import make_user

API = "/api/v1"


def _ago(days):
    return (datetime.now(UTC) - timedelta(days=days)).isoformat().replace("+00:00", "Z")


VIDEOS = {
    "vidAAAAAAA1": {"title": "Os mistérios de Marte", "channelId": "UCsmall", "views": "900000", "likes": "40000",
                    "comments": "2000", "duration": "PT12M30S", "published": _ago(30)},
    "vidBBBBBBB2": {"title": "Marte em 1 minuto", "channelId": "UCbig", "views": "50000", "likes": None,
                    "comments": None, "duration": "PT55S", "published": _ago(5)},
}
CHANNELS = {
    "UCsmall": {"subscriberCount": "20000", "viewCount": "2000000", "videoCount": "100", "hiddenSubscriberCount": False},
    "UCbig": {"subscriberCount": "0", "viewCount": "900000000", "videoCount": "3000", "hiddenSubscriberCount": True},
}


@pytest.fixture
def ytapi(monkeypatch):
    monkeypatch.setattr(get_settings(), "YOUTUBE_API_KEY", "test-key")
    yi.reset_state()
    calls = []

    def fake_get(path, params):
        calls.append((path, params))
        if path == "search":
            return {"items": [{"id": {"videoId": v}} for v in VIDEOS], "nextPageToken": "NEXT"}
        if path == "videos":
            items = []
            for vid in params["id"].split(","):
                v = VIDEOS[vid]
                st = {"viewCount": v["views"]}
                if v["likes"]:
                    st |= {"likeCount": v["likes"], "commentCount": v["comments"]}
                items.append({"id": vid, "snippet": {"title": v["title"], "channelId": v["channelId"], "channelTitle": v["channelId"],
                                                     "publishedAt": v["published"], "description": "d", "tags": ["astronomia"],
                                                     "thumbnails": {"high": {"url": "https://i.ytimg.com/x.jpg"}}},
                              "statistics": st, "contentDetails": {"duration": v["duration"]}})
            return {"items": items}
        if path == "channels":
            return {"items": [{"id": c, "snippet": {"thumbnails": {}}, "statistics": CHANNELS[c]} for c in params["id"].split(",")]}
        raise AssertionError(path)

    monkeypatch.setattr(yi, "_get", fake_get)
    yield calls
    yi.reset_state()


def test_unavailable_without_api_key(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "YOUTUBE_API_KEY", None)
    _, h = make_user()
    assert client.get(f"{API}/youtube/ideas/config", headers=h).json()["available"] is False
    assert client.post(f"{API}/youtube/ideas/search", json={"query": "marte"}, headers=h).status_code == 503


def test_search_returns_real_metrics_score_and_uses_cache(client, ytapi):
    _, h = make_user()
    body = {"query": "mistérios", "niche": "Astronomia", "country": "BR", "language": "pt", "period": "90d"}
    r = client.post(f"{API}/youtube/ideas/search", json=body, headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["next_page_token"] == "NEXT" and d["cached"] is False and d["query"] == "mistérios Astronomia"
    search_params = ytapi[0][1]
    assert search_params["regionCode"] == "BR" and search_params["relevanceLanguage"] == "pt" and "publishedAfter" in search_params
    a, b = d["items"]
    assert a["views"] == 900000 and a["duration_seconds"] == 750 and a["channel_subscribers"] == 20000
    assert a["relative_performance"] == 45.0 and a["url"].endswith("vidAAAAAAA1")
    assert a["opportunity"]["score"] >= 75 and a["opportunity"]["reasons"]
    assert any("temporais" in m for m in a["opportunity"]["missing"])
    # inscritos ocultos e curtidas ocultas: null, sem invenção
    assert b["channel_subscribers"] is None and b["likes"] is None and b["comments"] is None
    assert any("inscritos" in m for m in b["opportunity"]["missing"])
    # mesma pesquisa: cache (sem novas chamadas nem cota)
    used = yi.quota_used()
    n = len(ytapi)
    assert client.post(f"{API}/youtube/ideas/search", json=body, headers=h).json()["cached"] is True
    assert len(ytapi) == n and yi.quota_used() == used == 102


def test_filters_and_sorting(client, ytapi):
    _, h = make_user()
    q = {"query": "marte"}
    items = client.post(f"{API}/youtube/ideas/search", json={**q, "preset": "small_channels"}, headers=h).json()["items"]
    assert [i["video_id"] for i in items] == ["vidAAAAAAA1"]
    items = client.post(f"{API}/youtube/ideas/search", json={**q, "min_views": 100000}, headers=h).json()["items"]
    assert [i["video_id"] for i in items] == ["vidAAAAAAA1"]
    items = client.post(f"{API}/youtube/ideas/search", json={**q, "max_views": 100000}, headers=h).json()["items"]
    assert [i["video_id"] for i in items] == ["vidBBBBBBB2"]
    r = client.post(f"{API}/youtube/ideas/search", json={**q, "preset": "short"}, headers=h)
    assert ytapi[-3][1]["videoDuration"] == "short" and [i["video_id"] for i in r.json()["items"]] == ["vidBBBBBBB2"]
    assert client.post(f"{API}/youtube/ideas/search", json={}, headers=h).status_code == 422
    assert client.post(f"{API}/youtube/ideas/search", json={"query": "x", "country": "BRA"}, headers=h).status_code == 422


def test_daily_quota_and_user_limit(client, ytapi, monkeypatch):
    _, h = make_user()
    monkeypatch.setattr(get_settings(), "YOUTUBE_DAILY_QUOTA", 150)
    assert client.post(f"{API}/youtube/ideas/search", json={"query": "um"}, headers=h).status_code == 200
    r = client.post(f"{API}/youtube/ideas/search", json={"query": "dois"}, headers=h)
    assert r.status_code == 429 and r.json()["code"] == "youtube_quota"
    monkeypatch.setattr(get_settings(), "YOUTUBE_DAILY_QUOTA", 100000)
    monkeypatch.setattr(get_settings(), "YOUTUBE_SEARCHES_PER_USER_DAY", 0)
    _, h2 = make_user()
    assert client.post(f"{API}/youtube/ideas/search", json={"query": "tres"}, headers=h2).status_code == 429


def test_ideas_crud_and_isolation(client):
    _, ha = make_user()
    _, hb = make_user()
    ref = {"video_id": "vidAAAAAAA1", "title": "Os mistérios de Marte", "views": 900000, "evil": "x"}
    r = client.post(f"{API}/youtube/ideas", json={"title": "Mistérios de Marte", "niche": "Astronomia", "reference": ref}, headers=ha)
    assert r.status_code == 201
    idea = r.json()
    assert idea["status"] == "saved" and "evil" not in idea["reference"]
    assert idea["reference"]["url"] == "https://www.youtube.com/watch?v=vidAAAAAAA1"
    iid = idea["id"]
    p = client.patch(f"{API}/youtube/ideas/{iid}", json={"notes": "abordar por outro ângulo", "is_favorite": True,
                                                         "status": "in_production"}, headers=ha).json()
    assert p["is_favorite"] and p["status"] == "in_production" and p["notes"]
    assert len(client.get(f"{API}/youtube/ideas", params={"favorite": True}, headers=ha).json()["items"]) == 1
    assert client.get(f"{API}/youtube/ideas", headers=hb).json()["items"] == []
    assert client.patch(f"{API}/youtube/ideas/{iid}", json={"notes": "x"}, headers=hb).status_code == 404
    assert client.delete(f"{API}/youtube/ideas/{iid}", headers=hb).status_code == 404
    bad = client.post(f"{API}/youtube/ideas", json={"title": "x", "reference": {"video_id": "../../etc"}}, headers=ha)
    assert bad.status_code == 422
    assert client.delete(f"{API}/youtube/ideas/{iid}", headers=ha).status_code == 204
    assert client.get(f"{API}/youtube/ideas", headers=ha).json()["items"] == []
    ov = client.get(f"{API}/youtube/overview", headers=ha).json()
    assert ov["saved_ideas"] == []


def test_analysis_charges_existing_wallet_and_stores_result(client):
    u, h = make_user(balance=50)
    iid = client.post(f"{API}/youtube/ideas", json={"title": "Marte", "reference": {"video_id": "vidAAAAAAA1", "title": "Marte"}},
                      headers=h).json()["id"]
    q = client.get(f"{API}/youtube/ideas/{iid}/analysis/quote", headers=h).json()
    cost = q["credits"]
    assert cost > 0 and q["sufficient"]
    r = client.post(f"{API}/youtube/ideas/{iid}/analyze", headers={**h, "Idempotency-Key": "an-1"})
    assert r.status_code == 200, r.text
    job = r.json()
    assert job["status"] == "succeeded" and job["type"] == "yt_idea_analysis"
    # idempotente: a mesma chave não cobra de novo
    client.post(f"{API}/youtube/ideas/{iid}/analyze", headers={**h, "Idempotency-Key": "an-1"})
    with SessionLocal() as db:
        assert db.query(CreditWallet).filter_by(user_id=u.id).one().balance == 50 - cost
        idea = db.get(YoutubeIdea, __import__("uuid").UUID(iid))
        assert idea.reference["analysis"]["new_ideas"]
    tx = client.get(f"{API}/credits/transactions", params={"tool": "youtube"}, headers=h).json()["items"]
    assert any(t["tool"] == "youtube" for t in tx)
    assert client.get(f"{API}/youtube/overview", headers=h).json()["stats"]["credits_used"] == cost


def test_analysis_requires_reference_and_balance(client):
    _, h = make_user(balance=0)
    no_ref = client.post(f"{API}/youtube/ideas", json={"title": "Sem referência"}, headers=h).json()["id"]
    assert client.post(f"{API}/youtube/ideas/{no_ref}/analyze", headers=h).status_code == 422
    with_ref = client.post(f"{API}/youtube/ideas", json={"title": "x", "reference": {"video_id": "vidAAAAAAA1"}}, headers=h).json()["id"]
    assert client.post(f"{API}/youtube/ideas/{with_ref}/analyze", headers=h).status_code == 402


def test_score_is_none_with_insufficient_data():
    s = yi.score_item({"title": "x", "views": None, "channel_subscribers": None}, None, "abc")
    assert s["score"] is None and s["label"] == "Dados insuficientes"
