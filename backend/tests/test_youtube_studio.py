from datetime import timedelta

from app.core.db import SessionLocal
from app.models import (
    CreditReservation,
    CreditWallet,
    GenerationJob,
    VideoProject,
    YoutubeChannel,
    YoutubeChannelCredential,
    YoutubeIdea,
    YoutubePublication,
    utcnow,
)
from app.services import pricing
from tests.conftest import make_user

API = "/api/v1"


def test_overview_requires_auth(client):
    assert client.get(f"{API}/youtube/overview").status_code == 401


def test_overview_empty_has_no_invented_metrics(client):
    _, h = make_user()
    d = client.get(f"{API}/youtube/overview", headers=h).json()
    s = d["stats"]
    assert s["channels_connected"] == 0 and s["videos_produced"] == 0 and s["credits_used"] == 0
    assert s["total_views"] is None and s["total_subscribers"] is None
    for k in ("recent_productions", "recent_publications", "upcoming_schedules", "saved_ideas", "tasks_in_progress", "notifications"):
        assert d[k] == []
    assert "access_token_enc" not in str(d) and "refresh_token_enc" not in str(d)


def test_overview_counts_real_data_and_isolates_users(client):
    ua, ha = make_user()
    ub, hb = make_user()
    with SessionLocal() as db:
        ch = YoutubeChannel(user_id=ua.id, youtube_channel_id="UC1", title="Canal A", subscriber_count=1200,
                            view_count=50_000, last_synced_at=utcnow())
        unsynced = YoutubeChannel(user_id=ua.id, youtube_channel_id="UC2", title="Canal B", status="token_expired")
        db.add_all([ch, unsynced])
        db.flush()
        db.add(YoutubeChannelCredential(channel_id=ch.id, refresh_token_enc="secret", scopes=["x"]))
        p_ok = VideoProject(user_id=ua.id, type="youtube", title="Vídeo pronto", status="completed")
        p_fail = VideoProject(user_id=ua.id, type="youtube", title="Vídeo falhou", status="failed")
        db.add_all([p_ok, p_fail, VideoProject(user_id=ua.id, type="clips", title="Clipe", status="completed")])
        db.add(YoutubeIdea(user_id=ua.id, title="Ideia salva"))
        db.add(YoutubeIdea(user_id=ua.id, title="Ideia apagada", deleted_at=utcnow()))
        db.add_all([
            YoutubePublication(user_id=ua.id, title="Publicado", status="published", published_at=utcnow()),
            YoutubePublication(user_id=ua.id, title="Agendado", status="scheduled", scheduled_at=utcnow() + timedelta(days=1)),
            YoutubePublication(user_id=ua.id, title="Aguardando", status="awaiting_approval"),
        ])
        job = GenerationJob(user_id=ua.id, type="yt_script", status="succeeded", cost_credits=10, idempotency_key="k1")
        running = GenerationJob(user_id=ua.id, type="yt_render", status="running", cost_credits=0, idempotency_key="k2")
        other = GenerationJob(user_id=ua.id, type="clips_process", status="succeeded", cost_credits=7, idempotency_key="k3")
        db.add_all([job, running, other])
        db.flush()
        wallet = db.query(CreditWallet).filter_by(user_id=ua.id).one()
        db.add_all([
            CreditReservation(wallet_id=wallet.id, user_id=ua.id, job_id=job.id, amount=10, status="confirmed"),
            CreditReservation(wallet_id=wallet.id, user_id=ua.id, job_id=other.id, amount=7, status="confirmed"),
        ])
        db.commit()

    s = client.get(f"{API}/youtube/overview", headers=ha).json()
    st = s["stats"]
    assert st["channels_connected"] == 1 and st["channels_attention"] == 1
    assert st["videos_produced"] == 1 and st["productions_failed"] == 1
    assert st["videos_published"] == 1 and st["awaiting_publication"] == 2
    assert st["productions_in_progress"] == 1
    assert st["total_views"] == 50_000 and st["total_subscribers"] == 1200
    assert st["credits_used"] == 10
    assert [i["title"] for i in s["saved_ideas"]] == ["Ideia salva"]
    assert len(s["upcoming_schedules"]) == 1 and len(s["recent_productions"]) == 2
    assert "secret" not in str(s)

    b = client.get(f"{API}/youtube/overview", headers=hb).json()
    assert b["stats"]["channels_connected"] == 0 and b["recent_productions"] == [] and b["stats"]["credits_used"] == 0


def test_youtube_prices_are_admin_editable():
    assert pricing.EDITABLE["PRICE_YT_SCRIPT"][1] == "Estúdio YouTube"


def test_project_filters_accept_youtube(client):
    _, h = make_user()
    assert client.get(f"{API}/projects", params={"type": "youtube"}, headers=h).json()["total"] == 0
    assert client.get(f"{API}/credits/transactions", params={"tool": "youtube"}, headers=h).status_code == 200
