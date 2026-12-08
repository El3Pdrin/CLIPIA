from tests.conftest import make_user

API = "/api/v1"


def test_stats_are_real_and_isolated(client):
    _, ha = make_user(balance=50)
    _, hb = make_user(balance=50)
    client.post(f"{API}/projects", json={"type": "clips", "title": "A"}, headers=ha)
    client.post(f"{API}/projects", json={"type": "stories", "title": "B"}, headers=ha)
    sa = client.get(f"{API}/users/me/stats", headers=ha).json()
    sb = client.get(f"{API}/users/me/stats", headers=hb).json()
    assert sa["clips_projects"] == 1 and sa["stories_projects"] == 1
    assert sa["videos_processed"] == 0 and sa["credits_consumed_30d"] == 0
    assert sb["clips_projects"] == 0 and sb["stories_projects"] == 0
    assert client.get(f"{API}/users/me/stats").status_code == 401


def test_projects_status_filter(client):
    _, h = make_user()
    client.post(f"{API}/projects", json={"type": "clips", "title": "Rascunho"}, headers=h)
    assert client.get(f"{API}/projects", params={"status": "draft"}, headers=h).json()["total"] == 1
    assert client.get(f"{API}/projects", params={"status": "completed"}, headers=h).json()["total"] == 0
    assert client.get(f"{API}/projects", params={"status": "bogus"}, headers=h).status_code == 422
