"""FASE 4 (bloco B4): animação real pela Runway (Gen-4 Turbo), sem rede: formato da requisição documentada, consulta da
tarefa, custo em reais, falhas com reembolso, cancelamento de tarefa que não começou, preço por segundo animado só
nas cenas marcadas, cena "vídeo" do Estúdio YouTube = imagem + animação, e segmentos já pagos reaproveitados (ou
retomados na Runway) depois de uma falha, sem pagar o provedor de novo."""
import base64
import json
import math
import uuid

import httpx
import pytest
from PIL import Image

from app.core.config import Settings, get_settings
from app.core.db import SessionLocal
from app.core.errors import ProviderError, ProviderNotConfigured
from app.media import ffmpeg
from app.models import GenerationJob, VideoAsset, VideoScene
from app.providers import registry, runway
from app.providers.runway import RunwayAnimation
from app.services import animation
from tests.conftest import make_user
from tests.test_youtube_production import P, _balance, _job, _new

API = "/api/v1"
KEY = "runway-test-key-value-000"
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


class FakeRunway:
    """Transporte simulado da Runway: cria tarefas task-1, task-2...; o status de cada consulta segue `statuses`
    (por tarefa, a última se repete); a saída é baixada de https://cdn.test/<id>.mp4."""

    def __init__(self, statuses=("PENDING", "RUNNING", "SUCCEEDED"), task=None, create=None, failure="INTERNAL.BAD_OUTPUT",
                 video=MP4):
        self.requests, self.statuses, self.created, self.polls = [], {}, 0, {}
        self.default = list(statuses)
        self.task = {"cost": {"credits": 25}} if task is None else task
        self.create, self.failure, self.video = list(create or []), failure, video

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        if req.url.host == "cdn.test":
            return httpx.Response(200, content=self.video)
        if req.method == "POST":
            if self.create:
                r = self.create.pop(0)
                if isinstance(r, Exception):
                    raise r
                if isinstance(r, httpx.Response):
                    return r
            self.created += 1
            return httpx.Response(200, json={"id": f"task-{self.created}"})
        tid = req.url.path.rsplit("/", 1)[-1]
        if req.method == "DELETE":
            return httpx.Response(204)
        seq = self.statuses.get(tid, self.default)
        i = self.polls.get(tid, 0)
        self.polls[tid] = i + 1
        st = seq[min(i, len(seq) - 1)]
        body = {"id": tid, "status": st}
        if st == "SUCCEEDED":
            body.update(output=[f"https://cdn.test/{tid}.mp4"], **self.task)
        if st == "FAILED":
            body["failureCode"] = self.failure
        return httpx.Response(200, json=body)

    def posts(self):
        return [r for r in self.requests if r.method == "POST"]

    def deletes(self):
        return [r for r in self.requests if r.method == "DELETE"]


@pytest.fixture
def keys(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "RUNWAY_API_KEY", KEY)
    monkeypatch.setattr(s, "USD_BRL_RATE", 5.5)
    monkeypatch.setattr(ffmpeg, "available", lambda: False)


def _provider(fake) -> RunwayAnimation:
    return RunwayAnimation(transport=httpx.MockTransport(fake), sleep=lambda *_: None)


def _use(monkeypatch, fake) -> RunwayAnimation:
    p = _provider(fake)
    monkeypatch.setattr(registry, "get_animation", lambda: p)
    return p


def _png(tmp_path, size=(64, 36)) -> str:
    path = tmp_path / "scene.png"
    Image.new("RGB", size, (30, 90, 200)).save(path)
    return str(path)


def _cents(credits) -> float:
    return credits * 0.01 * 5.5 * 100


# ---------------------------------------------------------------- provedor
def test_request_follows_documented_format_polls_task_and_records_cost(keys, tmp_path):
    fake, tasks = FakeRunway(), []
    out = tmp_path / "anim.mp4"
    r = _provider(fake).animate(image_path=_png(tmp_path), duration_seconds=5.3, aspect="9:16", out_path=str(out),
                                prompt="camera pans", seed=7, on_task=tasks.append)
    post = fake.posts()[0]
    assert str(post.url) == "https://api.dev.runwayml.com/v1/image_to_video"
    assert post.headers["Authorization"] == f"Bearer {KEY}" and post.headers["X-Runway-Version"] == "2024-11-06"
    body = json.loads(post.content)
    assert {k: body[k] for k in ("model", "ratio", "duration", "promptText", "seed")} == {
        "model": "gen4_turbo", "ratio": "720:1280", "duration": 6, "promptText": "camera pans", "seed": 7}
    assert body["promptImage"].startswith("data:image/jpeg;base64,") and base64.b64decode(body["promptImage"].split(",", 1)[1])
    assert tasks == ["task-1"] and fake.polls["task-1"] == 3  # PENDING → RUNNING → SUCCEEDED
    download = [q for q in fake.requests if q.url.host == "cdn.test"][0]
    assert "Authorization" not in download.headers  # a chave nunca vai para o CDN
    assert out.read_bytes() == MP4
    assert r.cost_cents == pytest.approx(_cents(25)) and r.data == {"model": "gen4_turbo", "task_id": "task-1", "credits": 25, "seconds": 6}
    assert "usage" not in r.data  # add_cost não pode contar como tokens de LLM


@pytest.mark.parametrize("seconds,expected", [(0.5, 2), (2, 2), (7.01, 8), (30, 10)])
def test_duration_is_an_integer_between_2_and_10(seconds, expected):
    assert runway.duration(seconds) == expected == animation.seconds(seconds)


def test_cost_falls_back_to_estimate_then_to_model_rate(keys, tmp_path):
    fake = FakeRunway(task={}, create=[httpx.Response(200, json={"id": "task-9", "estimatedCost": 30})])
    r = _provider(fake).animate(image_path=_png(tmp_path), duration_seconds=6, aspect="16:9", out_path=str(tmp_path / "a.mp4"))
    assert r.cost_cents == pytest.approx(_cents(30)) and json.loads(fake.posts()[0].content)["ratio"] == "1280:720"
    r = _provider(FakeRunway(task={})).animate(image_path=_png(tmp_path), duration_seconds=6, aspect="1:1",
                                               out_path=str(tmp_path / "b.mp4"))
    assert r.cost_cents == pytest.approx(_cents(6 * 5))


@pytest.mark.parametrize("failure,code", [("SAFETY.INPUT.IMAGE", "content_policy"), ("INTERNAL.BAD_OUTPUT", "animation_failed")])
def test_failed_task_is_a_technical_error(keys, tmp_path, failure, code):
    fake = FakeRunway(statuses=("RUNNING", "FAILED"), failure=failure)
    with pytest.raises(ProviderError) as e:
        _provider(fake).animate(image_path=_png(tmp_path), duration_seconds=5, aspect="9:16", out_path=str(tmp_path / "a.mp4"))
    assert e.value.code == code and KEY not in e.value.message


def test_timeout_cancels_a_task_that_did_not_start_and_keeps_a_running_one(keys, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "RUNWAY_TASK_TIMEOUT_SECONDS", 0)
    fake = FakeRunway(statuses=("THROTTLED",))
    with pytest.raises(ProviderError) as e:
        _provider(fake).animate(image_path=_png(tmp_path), duration_seconds=5, aspect="9:16", out_path=str(tmp_path / "a.mp4"))
    assert e.value.code == "animation_failed" and [str(d.url) for d in fake.deletes()] == ["https://api.dev.runwayml.com/v1/tasks/task-1"]
    fake = FakeRunway(statuses=("RUNNING",))
    with pytest.raises(ProviderError) as e:
        _provider(fake).animate(image_path=_png(tmp_path), duration_seconds=5, aspect="9:16", out_path=str(tmp_path / "a.mp4"))
    assert e.value.code == runway.TIMEOUT_CODE and not fake.deletes()  # já cobrada: fica para ser retomada


def test_create_retries_only_when_nothing_was_created(keys, tmp_path):
    img = _png(tmp_path)
    fake = FakeRunway(create=[httpx.ConnectError("x"), httpx.Response(429, json={"error": "rate"})])
    _provider(fake).animate(image_path=img, duration_seconds=5, aspect="9:16", out_path=str(tmp_path / "a.mp4"))
    assert len(fake.posts()) == 3
    fake = FakeRunway(create=[httpx.ReadTimeout("x")])
    with pytest.raises(ProviderError):
        _provider(fake).animate(image_path=img, duration_seconds=5, aspect="9:16", out_path=str(tmp_path / "a.mp4"))
    assert len(fake.posts()) == 1  # pode ter sido aceito: nunca reenvia (sem chave de idempotência)
    fake = FakeRunway(create=[httpx.Response(401, json={"error": f"bad key {KEY}"})])
    with pytest.raises(ProviderError) as e:
        _provider(fake).animate(image_path=img, duration_seconds=5, aspect="9:16", out_path=str(tmp_path / "a.mp4"))
    assert e.value.code == "provider_auth" and KEY not in e.value.message


def test_invalid_video_and_invalid_options_fail_cleanly(keys, monkeypatch, tmp_path):
    out = tmp_path / "a.mp4"
    with pytest.raises(ProviderError) as e:
        _provider(FakeRunway(video=b"<html>")).animate(image_path=_png(tmp_path), duration_seconds=5, aspect="9:16", out_path=str(out))
    assert e.value.code == "animation_download" and not out.exists()
    with pytest.raises(ProviderError) as e:
        _provider(FakeRunway()).animate(image_path=_png(tmp_path), duration_seconds=5, aspect="4:3", out_path=str(out))
    assert e.value.code == "animation_aspect"
    monkeypatch.setattr(get_settings(), "RUNWAY_VIDEO_MODEL", "gen9")
    with pytest.raises(ProviderError):
        _provider(FakeRunway()).animate(image_path=_png(tmp_path), duration_seconds=5, aspect="9:16", out_path=str(out))
    monkeypatch.setattr(get_settings(), "RUNWAY_API_KEY", None)
    with pytest.raises(ProviderNotConfigured):
        _provider(FakeRunway()).animate(image_path=_png(tmp_path), duration_seconds=5, aspect="9:16", out_path=str(out))


def test_resume_polls_the_existing_task_without_creating_another(keys, tmp_path):
    fake = FakeRunway(statuses=("SUCCEEDED",))
    r = _provider(fake).resume(task_id="task-77", duration_seconds=8, out_path=str(tmp_path / "a.mp4"))
    assert not fake.posts() and r.data["task_id"] == "task-77" and r.cost_cents == pytest.approx(_cents(25))


def test_registry_and_production_settings():
    s = get_settings()
    old = s.ANIMATION_PROVIDER
    s.ANIMATION_PROVIDER = "runway"
    registry.get_animation.cache_clear()
    try:
        assert isinstance(registry.get_animation(), RunwayAnimation)
    finally:
        s.ANIMATION_PROVIDER = old
        registry.get_animation.cache_clear()
    base = dict(_env_file=None, ENV="production", ANIMATION_PROVIDER="runway")
    errors = " ".join(Settings(**base).production_errors())
    assert "RUNWAY_API_KEY" in errors and "USD_BRL_RATE" in errors
    ok = " ".join(Settings(**base, RUNWAY_API_KEY="k", USD_BRL_RATE=5.5).production_errors())
    assert "RUNWAY" not in ok and "USD_BRL_RATE" not in ok
    d = Settings(_env_file=None)
    assert d.RUNWAY_VIDEO_MODEL == "gen4_turbo" and d.PRICE_ANIMATION_PER_SECOND == 6


# ---------------------------------------------------------------- Vídeo 3D
def _story(client, h, animate: set[int], duration=30):
    p = client.post(f"{API}/projects", json={"type": "stories", "title": "História"}, headers=h).json()
    job = client.post(f"{API}/stories/projects/{p['id']}/script",
                      json={"prompt": "Uma aventura no fundo do mar", "duration_seconds": duration}, headers=h).json()
    assert job["status"] == "succeeded", job
    script = client.get(f"{API}/projects/{p['id']}", headers=h).json()["script"]
    body = {**script, "scenes": [{**s, "animate": i in animate} for i, s in enumerate(script["scenes"])]}
    assert client.put(f"{API}/stories/projects/{p['id']}/script", json=body, headers=h).status_code == 200
    return p["id"], script["scenes"]


def _cache(pid):
    with SessionLocal() as db:
        return db.query(VideoAsset).filter(VideoAsset.project_id == uuid.UUID(pid), VideoAsset.kind.in_(animation.CACHE_KINDS)).all()


def test_story_charges_only_marked_scenes_per_second(client, monkeypatch, keys):
    fake = FakeRunway()
    _use(monkeypatch, fake)
    u, h = make_user(balance=1000)
    pid, scenes = _story(client, h, {0})
    secs = animation.seconds(scenes[0]["duration_seconds"])
    q = client.post(f"{API}/stories/projects/{pid}/quote", headers=h).json()
    assert q["credits"] == 18 + 6 * secs
    assert q["breakdown"][-1] == {"item": f"Animação com IA: 1 cena(s), {secs}s animados", "credits": 6 * secs}
    before = _balance(u.id)
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers=h).json()
    assert g["status"] == "succeeded", g
    assert before - _balance(u.id) == 18 + 6 * secs and len(fake.posts()) == 1  # só a cena marcada vai à Runway
    assert json.loads(fake.posts()[0].content)["duration"] == secs
    d = client.get(f"{API}/projects/{pid}", headers=h).json()
    assert d["scenes"][0]["output_asset_id"] and all(s["output_asset_id"] is None for s in d["scenes"][1:])
    assert not any(a["kind"].startswith("anim_cache") for a in d["assets"])  # segmentos guardados ficam ocultos
    with SessionLocal() as db:
        j = db.get(GenerationJob, uuid.UUID(g["id"]))
        assert j.provider_cost_cents >= math.ceil(_cents(25))
        vid = db.get(VideoAsset, uuid.UUID(d["scenes"][0]["output_asset_id"]))
        assert vid.kind == "scene_video" and not vid.is_mock
    # edição de legenda: a animação paga é reaproveitada, sem nova cobrança de animação
    before = _balance(u.id)
    e = client.post(f"{API}/stories/projects/{pid}/edits",
                    json={"edit_type": "caption", "scene_id": d["scenes"][0]["id"], "payload": {"caption": "Nova"}}, headers=h).json()
    assert e["status"] == "succeeded" and len(fake.posts()) == 1 and before - _balance(u.id) == get_settings().PRICE_CAPTION_EDIT
    # concluída com sucesso: o segmento guardado sai na limpeza seguinte
    with SessionLocal() as db:
        animation.cleanup(db, uuid.UUID(pid))
        db.commit()
    assert not _cache(pid)


def test_story_without_animation_does_not_need_the_animation_provider(client, monkeypatch, keys):
    from app.providers.media_ai import NoAnimation

    monkeypatch.setattr(registry, "get_animation", lambda: NoAnimation())
    _, h = make_user(balance=500)
    pid, _ = _story(client, h, set())
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers=h).json()
    assert g["status"] == "succeeded" and g["cost_credits"] == 18


def test_failure_refunds_and_retry_reuses_the_paid_segment(client, monkeypatch, keys):
    fake = FakeRunway()
    fake.statuses["task-2"] = ["FAILED"]  # a segunda cena animada falha depois que a primeira já foi paga
    _use(monkeypatch, fake)
    u, h = make_user(balance=1000)
    pid, _ = _story(client, h, {0, 1})
    before = _balance(u.id)
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers={**h, "Idempotency-Key": "g1"}).json()
    assert g["status"] == "failed" and _balance(u.id) == before  # reembolso integral
    with SessionLocal() as db:
        j = db.get(GenerationJob, uuid.UUID(g["id"]))
        assert j.failure_kind == "technical" and j.provider_cost_cents >= math.ceil(_cents(25))  # perda registrada
    kept = [a for a in _cache(pid) if a.kind == animation.KIND]
    assert len(kept) == 1 and kept[0].meta["status"] == "ready" and kept[0].meta["task_id"] == "task-1"
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers={**h, "Idempotency-Key": "g2"}).json()
    assert g["status"] == "succeeded", g
    assert len(fake.posts()) == 3  # task-1 reaproveitada; só a cena que falhou é gerada de novo
    with SessionLocal() as db:
        j = db.get(GenerationJob, uuid.UUID(g["id"]))
        assert any(e.get("data", {}).get("reused") for e in j.logs)
        assert j.provider_cost_cents < math.ceil(2 * _cents(25))  # o segmento reaproveitado não é custo de novo


def test_task_still_running_after_failure_is_resumed_not_recreated(client, monkeypatch, keys):
    monkeypatch.setattr(get_settings(), "RUNWAY_TASK_TIMEOUT_SECONDS", 0)
    fake = FakeRunway(statuses=("RUNNING",))
    _use(monkeypatch, fake)
    u, h = make_user(balance=1000)
    pid, scenes = _story(client, h, {0})
    secs = animation.seconds(scenes[0]["duration_seconds"])
    before = _balance(u.id)
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers={**h, "Idempotency-Key": "g1"}).json()
    assert g["status"] == "failed" and g["error_code"] == runway.TIMEOUT_CODE and _balance(u.id) == before
    pending = [a for a in _cache(pid) if a.kind == animation.KIND]
    assert pending[0].meta["status"] == "pending" and pending[0].meta["task_id"] == "task-1"
    assert pending[0].meta["cost_recorded"] is True
    with SessionLocal() as db:  # tarefa em execução será cobrada: o custo entra no job que falhou
        assert db.get(GenerationJob, uuid.UUID(g["id"])).provider_cost_cents >= math.ceil(_cents(5 * secs))
    fake.default = ["SUCCEEDED"]
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers={**h, "Idempotency-Key": "g2"}).json()
    assert g["status"] == "succeeded", g
    assert len(fake.posts()) == 1 and not fake.deletes()  # retomada na Runway, sem criar (nem pagar) outra tarefa
    with SessionLocal() as db:  # custo já registrado no job anterior: não é contado duas vezes
        assert db.get(GenerationJob, uuid.UUID(g["id"])).provider_cost_cents < math.ceil(_cents(25))


# ---------------------------------------------------------------- Estúdio YouTube
def test_youtube_video_scene_costs_image_plus_seconds_and_reuses_after_failure(client, monkeypatch, keys):
    fake = FakeRunway()
    _use(monkeypatch, fake)
    u, h = make_user(balance=3000)
    pid = _new(client, h)["id"]
    _job(client, f"{P}/{pid}/script", h, f"s-{pid}")
    client.post(f"{P}/{pid}/approve", json={"step": "script"}, headers=h)
    from app.models import VideoProject
    from app.services import youtube_production as prod

    with SessionLocal() as db:
        sc = db.query(VideoScene).filter(VideoScene.project_id == uuid.UUID(pid)).order_by(VideoScene.index).first()
        sid, secs = str(sc.id), prod._anim_seconds(db.get(VideoProject, uuid.UUID(pid)), sc)
        assert secs >= animation.seconds(sc.duration_seconds or 8)
    assert client.patch(f"{P}/{pid}/scenes/{sid}", json={"media_type": "video"}, headers=h).status_code == 200
    q = client.get(f"{P}/{pid}/quote", params={"step": "scene_image", "scene_id": sid}, headers=h).json()
    assert q["credits"] == 4 + 6 * secs
    q = client.get(f"{P}/{pid}/quote", params={"step": "produce"}, headers=h).json()
    assert {"item": f"Animação com IA (1 cena(s), {secs}s animados)", "credits": 6 * secs} in q["breakdown"]
    # a narração falha depois da animação paga: reembolso integral e segmento guardado
    tts = registry.get_tts()
    orig = type(tts).synthesize
    monkeypatch.setattr(type(tts), "synthesize", lambda self, **kw: (_ for _ in ()).throw(ProviderError("TTS fora", code="tts_down")))
    before = _balance(u.id)
    job = _job(client, f"{P}/{pid}/produce", h, "p1")
    assert job["status"] == "failed" and _balance(u.id) == before and len(fake.posts()) == 1
    monkeypatch.setattr(type(tts), "synthesize", orig)
    job = _job(client, f"{P}/{pid}/produce", h, "p2")
    assert job["status"] == "succeeded", job
    assert len(fake.posts()) == 1 and before - _balance(u.id) == q["credits"]  # reaproveitado, cobrado uma vez só
    assert json.loads(fake.posts()[0].content)["ratio"] == "1280:720"
    d = client.get(f"{P}/{pid}", headers=h).json()
    assert d["scenes"][0]["video_url"]


def test_youtube_animated_seconds_follow_the_narration_up_to_10s():
    from app.services import youtube_production as prod

    p = VideoScene(duration_seconds=8, narration="")
    proj = type("P", (), {"settings": {"brief": {"speech_rate": 1.0}}})()
    assert prod._anim_seconds(proj, p) == 8 and prod._scene_price(proj, p) == 4  # cena "imagem": sem animação
    p.meta = {"media_type": "video"}
    assert prod._scene_price(proj, p) == 4 + 48  # 8 s: imagem 4 + 48 da animação
    p.narration = "x" * int(14 * 9.2)  # ~9,2 s de fala
    assert prod._anim_seconds(proj, p) == 10
    p.narration = "x" * 14 * 30  # 30 s de fala: limite de 10 s animados (o resto congela)
    assert prod._anim_seconds(proj, p) == 10 and prod._scene_price(proj, p) == 64


# ---------------------------------------------------------------- correções da auditoria
def test_failed_regeneration_does_not_charge_again_for_the_previous_animation(client, monkeypatch, keys):
    """A1: regeneração completa que falha depois de animar devolve a animação anterior e a chave dela; a edição
    seguinte não cobra nem paga a Runway de novo por uma animação ainda válida."""
    fake = FakeRunway()
    _use(monkeypatch, fake)
    u, h = make_user(balance=3000)
    pid, scenes = _story(client, h, {0, 1})
    assert client.post(f"{API}/stories/projects/{pid}/generate", headers={**h, "Idempotency-Key": "g1"}).json()["status"] == "succeeded"
    first = client.get(f"{API}/projects/{pid}", headers=h).json()["scenes"]
    fake.statuses["task-4"] = ["FAILED"]  # regeneração: a cena 1 anima (task-3), a cena 2 falha (task-4)
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers={**h, "Idempotency-Key": "g2"}).json()
    assert g["status"] == "failed"
    after = client.get(f"{API}/projects/{pid}", headers=h).json()["scenes"]
    assert [s["output_asset_id"] for s in after[:2]] == [s["output_asset_id"] for s in first[:2]]
    assert [s["image_asset_id"] for s in after[:2]] == [s["image_asset_id"] for s in first[:2]]
    posts, before = len(fake.posts()), _balance(u.id)
    q = client.post(f"{API}/stories/projects/{pid}/edits",
                    json={"edit_type": "caption", "scene_id": after[0]["id"], "payload": {"caption": "Nova"}, "dry_run": True},
                    headers=h).json()
    assert q["credits"] == get_settings().PRICE_CAPTION_EDIT
    e = client.post(f"{API}/stories/projects/{pid}/edits",
                    json={"edit_type": "caption", "scene_id": after[0]["id"], "payload": {"caption": "Nova"}}, headers=h).json()
    assert e["status"] == "succeeded" and len(fake.posts()) == posts
    assert before - _balance(u.id) == get_settings().PRICE_CAPTION_EDIT


def test_turning_animation_off_and_on_again_reuses_the_paid_animation(client, monkeypatch, keys):
    fake = FakeRunway()
    _use(monkeypatch, fake)
    _, h = make_user(balance=3000)
    pid, _ = _story(client, h, {0})
    assert client.post(f"{API}/stories/projects/{pid}/generate", headers=h).json()["status"] == "succeeded"
    script = client.get(f"{API}/projects/{pid}", headers=h).json()["script"]
    for on in (False, True):
        body = {**script, "scenes": [{**s, "animate": on if i == 0 else False} for i, s in enumerate(script["scenes"])]}
        assert client.put(f"{API}/stories/projects/{pid}/script", json=body, headers=h).status_code == 200
    sid = client.get(f"{API}/projects/{pid}", headers=h).json()["scenes"][0]["id"]
    q = client.post(f"{API}/stories/projects/{pid}/edits",
                    json={"edit_type": "caption", "scene_id": sid, "payload": {"caption": "x"}, "dry_run": True}, headers=h).json()
    assert q["credits"] == get_settings().PRICE_CAPTION_EDIT and len(fake.posts()) == 1


def test_variable_mode_settles_only_the_base_and_keeps_the_fixed_animation_price(client, monkeypatch, keys):
    """M1: no modo variável, a animação não entra no custo base (nem em dobro) e o acerto final mantém o adicional."""
    from app.services import cost_engine

    model = {"id": "m", "active": True, "image_cents": 10, "animation_second_cents": 1000, "tts_minute_cents": 0,
             "render_minute_cents": 0, "fixed_cents": 0, "retry_factor": 1.0}
    monkeypatch.setattr(cost_engine, "selected_story_model", lambda: model)
    est = cost_engine.story_estimate(duration_seconds=30, scenes=5, include_animation=False)
    assert est["estimated_cost_cents"] == 50  # só imagens: animação cobrada à parte
    assert cost_engine.story_estimate(duration_seconds=30, scenes=5)["estimated_cost_cents"] == 50 + 30_000
    fake = FakeRunway()
    _use(monkeypatch, fake)
    _, h = make_user(balance=3000)
    pid, scenes = _story(client, h, {0})
    secs = animation.seconds(scenes[0]["duration_seconds"])
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers=h).json()
    assert g["status"] == "succeeded", g
    with SessionLocal() as db:
        j = db.get(GenerationJob, uuid.UUID(g["id"]))
        assert j.params["animation_credits"] == 6 * secs
        assert j.cost_credits >= 6 * secs  # o adicional fixo nunca é descontado pelo custo real da Runway


@pytest.mark.parametrize("statuses,create,code", [
    (("RUNNING", "FAILED"), None, "content_policy"),
    (("SUCCEEDED",), [httpx.ReadTimeout("x")], runway.UNCERTAIN_CODE),
])
def test_costs_charged_by_runway_without_delivery_are_recorded(client, monkeypatch, keys, statuses, create, code):
    """M3: recusa de segurança (não devolvida pela Runway) e criação sem resposta entram no custo do job."""
    fake = FakeRunway(statuses=statuses, create=create, failure="SAFETY.INPUT.TEXT")
    _use(monkeypatch, fake)
    u, h = make_user(balance=3000)
    pid, scenes = _story(client, h, {0})
    secs = animation.seconds(scenes[0]["duration_seconds"])
    before = _balance(u.id)
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers=h).json()
    assert g["status"] == "failed" and g["error_code"] == code and _balance(u.id) == before
    with SessionLocal() as db:
        assert db.get(GenerationJob, uuid.UUID(g["id"])).provider_cost_cents >= math.ceil(_cents(5 * secs))
    assert not _cache(pid)  # nada para retomar


def test_crash_during_polling_records_cost_and_keeps_the_task(client, monkeypatch, keys):
    """M3/B4d: queda do worker (tempo máximo) durante a espera: custo registrado e tarefa guardada para retomar."""
    from celery.exceptions import SoftTimeLimitExceeded

    fake = FakeRunway(statuses=("RUNNING",))
    p = _use(monkeypatch, fake)
    p._sleep = lambda *_: (_ for _ in ()).throw(SoftTimeLimitExceeded())
    _, h = make_user(balance=3000)
    pid, scenes = _story(client, h, {0})
    g = client.post(f"{API}/stories/projects/{pid}/generate", headers=h).json()
    assert g["status"] == "failed" and g["error_code"] == "timeout"
    row = [a for a in _cache(pid) if a.kind == animation.KIND][0]
    assert row.meta["task_id"] == "task-1" and row.meta["cost_recorded"] is True
    with SessionLocal() as db:
        assert db.get(GenerationJob, uuid.UUID(g["id"])).provider_cost_cents > 0


def test_refusal_limit_blocks_new_animations_before_charging(client, monkeypatch, keys):
    """M4: depois de várias recusas por conteúdo em 24 h, nova geração com animação é recusada antes de cobrar."""
    from app.models import utcnow

    _use(monkeypatch, FakeRunway())
    u, h = make_user(balance=3000)
    pid, _ = _story(client, h, {0})
    with SessionLocal() as db:
        for i in range(get_settings().ANIMATION_POLICY_REFUSALS_PER_DAY):
            db.add(GenerationJob(user_id=u.id, type="story_generate", status="failed", error_code="content_policy",
                                 idempotency_key=f"refusal-{i}", finished_at=utcnow()))
        db.commit()
    before = _balance(u.id)
    r = client.post(f"{API}/stories/projects/{pid}/generate", headers=h)
    assert r.status_code in (400, 422) and r.json()["code"] == "content_policy_limit" and _balance(u.id) == before
    pid2, _ = _story(client, h, set())  # sem animação: não é afetado
    assert client.post(f"{API}/stories/projects/{pid2}/generate", headers=h).json()["status"] == "succeeded"


def test_periodic_cleanup_removes_delivered_and_expired_segments(client, monkeypatch, keys):
    """M2: a tarefa de manutenção apaga os segmentos já entregues mesmo sem nova animação no projeto."""
    from datetime import timedelta

    from app.services import maintenance

    _use(monkeypatch, FakeRunway())
    _, h = make_user(balance=3000)
    pid, _ = _story(client, h, {0})
    assert client.post(f"{API}/stories/projects/{pid}/generate", headers=h).json()["status"] == "succeeded"
    assert _cache(pid)
    assert maintenance.cleanup_storage()["animation_cache_projects"] >= 1
    assert not _cache(pid)
    # segmento pendente antigo (tarefa expirada na Runway) também sai
    with SessionLocal() as db:
        from app.models import VideoProject, utcnow

        proj = db.get(VideoProject, uuid.UUID(pid))
        db.add(VideoAsset(user_id=proj.user_id, project_id=proj.id, kind=animation.KIND, storage_key="x/old.mp4",
                          content_type="video/mp4", meta={"key": "k", "status": "pending", "task_id": "t"},
                          created_at=utcnow() - timedelta(hours=25)))
        db.commit()
    animation.purge()
    assert not _cache(pid)
