from tests.conftest import make_user

API = "/api/v1"


def test_user_cannot_access_other_users_data(client):
    _, ha = make_user(balance=50, subscriber=True)
    _, hb = make_user(balance=50)
    p = client.post(f"{API}/projects", json={"type": "stories", "title": "Minha"}, headers=ha).json()
    c = client.post(f"{API}/characters", json={"name": "Lia"}, headers=ha).json()
    pay = client.post(f"{API}/payments/checkout", json={"package_id": "pequeno", "method": "pix"}, headers=ha).json()
    job = client.post(f"{API}/stories/projects/{p['id']}/script", json={"prompt": "Uma história sobre o mar"}, headers=ha).json()

    assert client.get(f"{API}/projects/{p['id']}", headers=hb).status_code == 404
    assert client.patch(f"{API}/projects/{p['id']}", json={"title": "x"}, headers=hb).status_code == 404
    assert client.delete(f"{API}/projects/{p['id']}", headers=hb).status_code == 404
    assert client.post(f"{API}/stories/projects/{p['id']}/generate", headers=hb).status_code == 404
    assert client.get(f"{API}/characters/{c['id']}", headers=hb).status_code == 404
    assert client.get(f"{API}/payments/{pay['id']}", headers=hb).status_code == 404
    assert client.post(f"{API}/payments/{pay['id']}/mock-approve", headers=hb).status_code == 404
    assert client.get(f"{API}/jobs/{job['id']}", headers=hb).status_code == 404
    assert client.get(f"{API}/projects", headers=hb).json()["total"] == 0
    detail = client.get(f"{API}/projects/{p['id']}", headers=ha).json()
    if detail["assets"]:
        assert client.get(f"{API}/files/{detail['assets'][0]['id']}/url", headers=hb).status_code == 404


def test_signed_local_url_requires_valid_signature(client):
    assert client.get(f"{API}/files/local", params={"key": "x", "exp": 9999999999, "sig": "bad"}).status_code == 403
