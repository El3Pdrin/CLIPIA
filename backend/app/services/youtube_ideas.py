"""Caçador de Ideias: pesquisa de vídeos públicos (YouTube Data API oficial), Índice de Oportunidade explicável,
ideias salvas e análise de referência por IA.

- Somente a API oficial (search.list, videos.list, channels.list). Sem scraping.
- Cota controlada: contador diário global + limite por usuário + cache dos resultados.
- Métricas ausentes na API ficam null (nunca estimadas). O índice usa apenas os dados disponíveis e explica cada fator.
"""
import hashlib
import json
import math
import re
import statistics
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import DomainError, NotFound, ProviderNotConfigured, UserInputError
from app.models import GenerationJob, User, YoutubeChannel, YoutubeIdea, utcnow
from app.providers import registry
from app.services import pricing
from app.services.jobs import add_cost, create_job, set_stage

API = "https://www.googleapis.com/youtube/v3"
COST_SEARCH = 100
COST_LIST = 1
HTTP_TIMEOUT = 15

NICHES = ["Curiosidades", "Histórias", "Mistérios", "Terror", "Ciência", "Astronomia", "Tecnologia",
          "Inteligência artificial", "Finanças", "Desenvolvimento pessoal", "Games", "Entretenimento",
          "Educação", "Animais", "Saúde e bem-estar"]
PERIODS = {"7d": 7, "30d": 30, "90d": 90, "365d": 365}
SORTS = ("relevance", "views", "date", "relative", "small_first")
PRESETS = ("high_performance", "small_channels", "large_channels", "short", "long")
SMALL_CHANNEL = 50_000
LARGE_CHANNEL = 500_000
SHORT_MAX = 240
LONG_MIN = 1200


class QuotaExceeded(DomainError):
    status_code = 429
    code = "youtube_quota"


# ---------- cache / cota (Redis; memória em dev/testes) ----------
_mem_cache: dict[str, tuple[float, str]] = {}
_mem_quota: dict[str, int] = {}
_lock = threading.Lock()


def _cache_get(key: str):
    r = ratelimit._client()
    if r is not None:
        try:
            v = r.get(f"ytc:{key}")
            return json.loads(v) if v else None
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        hit = _mem_cache.get(key)
        if hit and hit[0] > time.time():
            return json.loads(hit[1])
    return None


def _cache_set(key: str, value) -> None:
    ttl = get_settings().YOUTUBE_SEARCH_CACHE_SECONDS
    data = json.dumps(value)
    r = ratelimit._client()
    if r is not None:
        try:
            r.setex(f"ytc:{key}", ttl, data)
            return
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        if len(_mem_cache) > 500:
            _mem_cache.clear()
        _mem_cache[key] = (time.time() + ttl, data)


def _quota_key() -> str:
    # A cota do Google reinicia à meia-noite no horário do Pacífico; usamos o dia em UTC-8 como aproximação.
    return "ytq:" + (datetime.now(UTC) - timedelta(hours=8)).strftime("%Y-%m-%d")


def quota_used() -> int:
    r = ratelimit._client()
    if r is not None:
        try:
            return int(r.get(_quota_key()) or 0)
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        return _mem_quota.get(_quota_key(), 0)


def _consume_quota(units: int) -> None:
    limit = get_settings().YOUTUBE_DAILY_QUOTA
    r = ratelimit._client()
    if r is not None:
        try:
            k = _quota_key()
            n = r.incrby(k, units)
            r.expire(k, 172800)
            if n > limit:
                r.decrby(k, units)
                raise QuotaExceeded("O limite diário de pesquisas no YouTube foi atingido. Tente novamente amanhã.")
            return
        except QuotaExceeded:
            raise
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        k = _quota_key()
        if _mem_quota.get(k, 0) + units > limit:
            raise QuotaExceeded("O limite diário de pesquisas no YouTube foi atingido. Tente novamente amanhã.")
        _mem_quota[k] = _mem_quota.get(k, 0) + units


def reset_state() -> None:
    with _lock:
        _mem_cache.clear()
        _mem_quota.clear()


# ---------- HTTP ----------
def _get(path: str, params: dict) -> dict:
    """GET na YouTube Data API com a chave do servidor (nunca exposta ao frontend)."""
    try:
        with httpx.Client(timeout=HTTP_TIMEOUT) as c:
            r = c.get(f"{API}/{path}", params={**params, "key": get_settings().YOUTUBE_API_KEY})
    except httpx.HTTPError as e:
        raise DomainError("O YouTube não respondeu. Tente novamente em instantes.", code="youtube_unavailable") from e
    if r.status_code == 403 and "quota" in r.text.lower():
        raise QuotaExceeded("A cota diária da API do YouTube foi atingida. Tente novamente amanhã.")
    if r.status_code == 400:
        raise UserInputError("Parâmetros de pesquisa inválidos.", code="youtube_bad_request")
    if r.status_code != 200:
        raise DomainError("O YouTube não respondeu como esperado. Tente novamente.", code="youtube_unavailable")
    return r.json()


def status() -> dict:
    if not get_settings().YOUTUBE_API_KEY:
        return {"available": False, "message": "A pesquisa no YouTube ainda não foi configurada pelo administrador."}
    return {"available": True, "message": None}


# ---------- pesquisa ----------
def _iso_duration(v: str | None) -> int | None:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", v or "")
    if not m or not v:
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def build_query(f: dict) -> str:
    parts = [f.get(k) or "" for k in ("query", "niche", "subniche", "keyword")]
    q = " ".join(p.strip() for p in parts if p and p.strip())
    if len(q) < 2:
        raise UserInputError("Informe um termo de busca ou escolha um nicho.", code="query_required")
    return q[:200]


def search(user: User, f: dict) -> dict:
    if not status()["available"]:
        raise ProviderNotConfigured(status()["message"])
    q = build_query(f)
    period = f.get("period") or "any"
    duration = f.get("duration") or "any"
    preset = f.get("preset")
    if preset == "short":
        duration = "short"
    elif preset == "long":
        duration = "long"
    sort = f.get("sort") or "relevance"
    api_params = {
        "part": "snippet", "type": "video", "maxResults": 25, "q": q, "safeSearch": "moderate",
        "order": {"views": "viewCount", "date": "date"}.get(sort, "relevance"),
    }
    if f.get("country"):
        api_params["regionCode"] = f["country"].upper()
    if f.get("language"):
        api_params["relevanceLanguage"] = f["language"].lower()
    if period in PERIODS:
        after = datetime.now(UTC) - timedelta(days=PERIODS[period])
        api_params["publishedAfter"] = after.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    if duration in ("short", "medium", "long"):
        api_params["videoDuration"] = duration
    if f.get("page_token"):
        api_params["pageToken"] = f["page_token"][:200]

    key = hashlib.sha256(json.dumps(api_params, sort_keys=True).encode()).hexdigest()
    raw = _cache_get(key)
    cached = raw is not None
    if raw is None:
        s = get_settings()
        if not ratelimit.hit(f"ytsearch:{user.id}", s.YOUTUBE_SEARCHES_PER_USER_DAY, 86400):
            raise QuotaExceeded(f"Você atingiu o limite de {s.YOUTUBE_SEARCHES_PER_USER_DAY} pesquisas por dia. "
                                "Resultados já pesquisados continuam disponíveis.")
        _consume_quota(COST_SEARCH + 2 * COST_LIST)
        raw = _fetch(api_params)
        _cache_set(key, raw)

    items = [_enrich(v, raw["channels"].get(v["channel_id"]), q) for v in raw["videos"]]
    _score_all(items, q)
    items = _apply_filters(items, f, preset)
    if sort == "relative":
        items.sort(key=lambda i: (i["relative_performance"] is None, -(i["relative_performance"] or 0)))
    elif sort == "small_first":
        items.sort(key=lambda i: (i["channel_subscribers"] is None, i["channel_subscribers"] or 0))
    return {"items": items, "next_page_token": raw.get("next_page_token"), "cached": cached, "query": q}


def _fetch(api_params: dict) -> dict:
    res = _get("search", api_params)
    ids = [it["id"]["videoId"] for it in res.get("items", []) if it.get("id", {}).get("videoId")]
    videos, channels = [], {}
    if ids:
        vres = _get("videos", {"part": "snippet,statistics,contentDetails", "id": ",".join(ids), "maxResults": 50})
        for v in vres.get("items", []):
            sn, st, cd = v.get("snippet", {}), v.get("statistics", {}), v.get("contentDetails", {})
            th = sn.get("thumbnails", {})
            videos.append({
                "video_id": v["id"],
                "title": sn.get("title", ""),
                "description": (sn.get("description") or "")[:3000],
                "tags": (sn.get("tags") or [])[:30],
                "channel_id": sn.get("channelId"),
                "channel_title": sn.get("channelTitle", ""),
                "published_at": sn.get("publishedAt"),
                "thumbnail_url": next((th[k]["url"] for k in ("high", "medium", "default") if k in th), None),
                "duration_seconds": _iso_duration(cd.get("duration")),
                "views": _int(st.get("viewCount")),
                "likes": _int(st.get("likeCount")),
                "comments": _int(st.get("commentCount")),
            })
        cids = sorted({v["channel_id"] for v in videos if v["channel_id"]})
        if cids:
            cres = _get("channels", {"part": "snippet,statistics", "id": ",".join(cids), "maxResults": 50})
            for c in cres.get("items", []):
                sn, st = c.get("snippet", {}), c.get("statistics", {})
                th = sn.get("thumbnails", {})
                hidden = bool(st.get("hiddenSubscriberCount"))
                channels[c["id"]] = {
                    "subscribers": None if hidden else _int(st.get("subscriberCount")),
                    "views": _int(st.get("viewCount")),
                    "videos": _int(st.get("videoCount")),
                    "thumbnail_url": next((th[k]["url"] for k in ("default", "medium") if k in th), None),
                }
    return {"videos": videos, "channels": channels, "next_page_token": res.get("nextPageToken")}


def _enrich(v: dict, ch: dict | None, q: str) -> dict:
    ch = ch or {}
    avg = (ch["views"] / ch["videos"]) if ch.get("views") and ch.get("videos") else None
    return {
        **v,
        "url": f"https://www.youtube.com/watch?v={v['video_id']}",
        "channel_url": f"https://www.youtube.com/channel/{v['channel_id']}" if v.get("channel_id") else None,
        "channel_thumbnail_url": ch.get("thumbnail_url"),
        "channel_subscribers": ch.get("subscribers"),
        "channel_avg_views": round(avg) if avg else None,
        "relative_performance": round(v["views"] / avg, 2) if avg and v.get("views") is not None else None,
    }


# ---------- Índice de Oportunidade (explicável) ----------
def _age_days(published: str | None) -> float | None:
    if not published:
        return None
    try:
        d = datetime.fromisoformat(published.replace("Z", "+00:00"))
    except ValueError:
        return None
    return max(1.0, (datetime.now(UTC) - d).total_seconds() / 86400)


def _fmt(n: float) -> str:
    return f"{n:,.0f}".replace(",", ".")


def score_item(it: dict, median_views: float | None, q: str) -> dict:
    """Retorna {score, label, factors, reasons}. Fatores sem dados não entram (e são informados)."""
    factors, reasons, missing = [], [], []
    views, subs = it.get("views"), it.get("channel_subscribers")

    def add(key, label, pts, maxp, reason=None):
        factors.append({"key": key, "label": label, "points": round(pts, 1), "max": maxp})
        if reason and pts >= maxp * 0.6:
            reasons.append(reason)

    if views is not None and subs:
        ratio = views / subs
        add("views_subs", "Visualizações x inscritos", 30 * min(1, math.log10(1 + ratio) / math.log10(6)), 30,
            f"Visualizações {ratio:.1f}x maiores que o número de inscritos do canal.")
    else:
        missing.append("relação com inscritos (inscritos ocultos ou indisponíveis)")
    rel = it.get("relative_performance")
    if rel is not None:
        add("relative", "Desempenho relativo ao canal", 25 * min(1, math.log10(1 + rel) / math.log10(11)), 25,
            f"Desempenho {rel:.1f}x acima da média de visualizações por vídeo do canal.")
    else:
        missing.append("média do canal")
    age = _age_days(it.get("published_at"))
    if views is not None and age:
        vpd = views / age
        add("velocity", "Visualizações por dia", 20 * min(1, math.log10(1 + vpd) / 5), 20,
            f"Média de {_fmt(vpd)} visualizações por dia desde a publicação.")
    if views is not None and median_views:
        add("theme", "Popularidade do tema", 10 * min(1, (views / median_views) / 3), 10,
            "Acima da mediana dos vídeos encontrados para este tema.")
    tokens = {t for t in re.findall(r"\w{3,}", q.lower())}
    if tokens:
        text = (it.get("title", "") + " " + " ".join(it.get("tags") or [])).lower()
        frac = sum(1 for t in tokens if t in text) / len(tokens)
        add("relevance", "Relevância para a busca", 10 * frac, 10, "Tema diretamente relacionado à sua pesquisa.")
    if views and (it.get("likes") is not None or it.get("comments") is not None):
        eng = ((it.get("likes") or 0) + (it.get("comments") or 0)) / views
        add("engagement", "Engajamento", 5 * min(1, eng / 0.05), 5, f"Engajamento de {eng * 100:.1f}% (curtidas e comentários).")
    else:
        missing.append("engajamento (curtidas/comentários ocultos)")
    missing.append("crescimento ao longo do tempo (sem dados temporais suficientes)")

    maxsum = sum(f["max"] for f in factors)
    if len(factors) < 2 or maxsum == 0:
        return {"score": None, "label": "Dados insuficientes", "factors": factors, "reasons": reasons, "missing": missing}
    score = round(100 * sum(f["points"] for f in factors) / maxsum)
    if subs is not None and subs <= SMALL_CHANNEL and score >= 60:
        reasons.append("Canal pequeno com bom resultado: indica espaço para novos criadores no tema.")
    label = "Alta oportunidade" if score >= 75 else "Oportunidade moderada" if score >= 50 else "Baixa oportunidade"
    return {"score": score, "label": label, "factors": factors, "reasons": reasons[:5], "missing": missing}


def _score_all(items: list[dict], q: str) -> None:
    vs = [i["views"] for i in items if i.get("views") is not None]
    med = statistics.median(vs) if vs else None
    for it in items:
        it["opportunity"] = score_item(it, med, q)


def _apply_filters(items: list[dict], f: dict, preset: str | None) -> list[dict]:
    def keep(i):
        v, s, d = i.get("views"), i.get("channel_subscribers"), i.get("duration_seconds")
        if f.get("min_views") is not None and (v is None or v < f["min_views"]):
            return False
        if f.get("max_views") is not None and (v is None or v > f["max_views"]):
            return False
        if f.get("min_subscribers") is not None and (s is None or s < f["min_subscribers"]):
            return False
        if f.get("max_subscribers") is not None and (s is None or s > f["max_subscribers"]):
            return False
        if preset == "high_performance" and (i["opportunity"]["score"] or 0) < 70:
            return False
        if preset == "small_channels" and (s is None or s > SMALL_CHANNEL):
            return False
        if preset == "large_channels" and (s is None or s < LARGE_CHANNEL):
            return False
        if preset == "short" and (d is None or d > SHORT_MAX):
            return False
        if preset == "long" and (d is None or d < LONG_MIN):
            return False
        return True

    return [i for i in items if keep(i)]


# ---------- ideias salvas ----------
REFERENCE_KEYS = ("video_id", "title", "description", "channel_id", "channel_title", "published_at", "thumbnail_url",
                  "duration_seconds", "views", "likes", "comments", "channel_subscribers", "url", "opportunity")


def clean_reference(ref: dict | None) -> dict:
    if not ref:
        return {}
    out = {k: ref.get(k) for k in REFERENCE_KEYS if k in ref}
    vid = str(out.get("video_id") or "")
    if not re.fullmatch(r"[\w-]{6,20}", vid):
        raise UserInputError("Referência de vídeo inválida.", code="bad_reference")
    out["url"] = f"https://www.youtube.com/watch?v={vid}"
    for k in ("title", "channel_title"):
        out[k] = str(out.get(k) or "")[:300]
    out["description"] = str(out.get("description") or "")[:3000]
    thumb = str(out.get("thumbnail_url") or "")
    out["thumbnail_url"] = thumb[:500] if thumb.startswith("https://") else None
    for k in ("duration_seconds", "views", "likes", "comments", "channel_subscribers"):
        if k in out:
            out[k] = out[k] if isinstance(out[k], int) and not isinstance(out[k], bool) else None
    for k in ("channel_id", "published_at"):
        if k in out:
            out[k] = str(out[k] or "")[:64]
    opp = out.get("opportunity")
    out["opportunity"] = opp if isinstance(opp, dict) and len(json.dumps(opp, default=str)) <= 4000 else None
    out["saved_at"] = utcnow().isoformat()
    return out


def _check_channel(db: Session, user_id, channel_id) -> None:
    if channel_id is None:
        return
    ch = db.get(YoutubeChannel, channel_id)
    if ch is None or ch.user_id != user_id or ch.status == "disconnected":
        raise NotFound("Canal não encontrado")


def get_idea(db: Session, user_id, idea_id: uuid.UUID) -> YoutubeIdea:
    i = db.get(YoutubeIdea, idea_id)
    if i is None or i.user_id != user_id or i.deleted_at is not None:
        raise NotFound("Ideia não encontrada")
    return i


def create_idea(db: Session, user_id, data: dict) -> YoutubeIdea:
    _check_channel(db, user_id, data.get("channel_id"))
    if db.query(YoutubeIdea).filter(YoutubeIdea.user_id == user_id, YoutubeIdea.deleted_at.is_(None)).count() >= 1000:
        raise UserInputError("Limite de 1.000 ideias salvas atingido.", code="ideas_limit")
    idea = YoutubeIdea(user_id=user_id, title=data["title"], topic=data.get("topic") or "", niche=data.get("niche") or "",
                       notes=data.get("notes") or "", channel_id=data.get("channel_id"),
                       is_favorite=bool(data.get("is_favorite")), reference=clean_reference(data.get("reference")))
    db.add(idea)
    db.flush()
    return idea


def update_idea(db: Session, user_id, idea_id, data: dict) -> YoutubeIdea:
    idea = get_idea(db, user_id, idea_id)
    if "channel_id" in data:
        _check_channel(db, user_id, data["channel_id"])
    for k in ("title", "topic", "niche", "notes", "status", "channel_id", "is_favorite"):
        if k in data:
            setattr(idea, k, data[k] if data[k] is not None or k == "channel_id" else getattr(idea, k))
    return idea


def serialize_idea(i: YoutubeIdea) -> dict:
    return {
        "id": str(i.id), "title": i.title, "topic": i.topic, "niche": i.niche, "notes": i.notes, "status": i.status,
        "is_favorite": i.is_favorite, "channel_id": str(i.channel_id) if i.channel_id else None,
        "reference": i.reference or {}, "created_at": i.created_at.isoformat() if i.created_at else None,
        "updated_at": i.updated_at.isoformat() if i.updated_at else None,
    }


# ---------- análise por IA (cobrada pela carteira existente) ----------
def analysis_cost() -> int:
    return int(pricing.value("PRICE_YT_IDEA_ANALYSIS"))


def start_analysis(db: Session, user: User, idea: YoutubeIdea, idem_key: str) -> tuple[GenerationJob, bool]:
    if not (idea.reference or {}).get("video_id"):
        raise UserInputError("Esta ideia não tem um vídeo de referência para analisar.", code="no_reference")
    registry.assert_enabled(db, "llm")
    llm = registry.get_llm()
    if not llm.configured():
        raise ProviderNotConfigured("Análise por IA aguardando configuração")
    running = db.scalar(select(GenerationJob.id).where(GenerationJob.user_id == user.id, GenerationJob.type == "yt_idea_analysis",
                                                       GenerationJob.status.in_(("queued", "running")),
                                                       GenerationJob.params["idea_id"].as_string() == str(idea.id)))
    if running:
        raise DomainError("Uma análise desta ideia já está em andamento.", code="analysis_running")
    return create_job(db, user=user, project=None, type_="yt_idea_analysis", cost=analysis_cost(),
                      params={"idea_id": str(idea.id)}, idem_key=idem_key, is_mock=llm.is_mock)


def handle_analysis(db: Session, job: GenerationJob) -> None:
    idea = db.get(YoutubeIdea, uuid.UUID(job.params["idea_id"]))
    if idea is None or idea.user_id != job.user_id or idea.deleted_at is not None:
        raise UserInputError("A ideia foi removida antes da análise.", code="idea_missing")
    set_stage(db, job, "analyzing", 30, "Analisando o vídeo de referência")
    r = registry.get_llm().analyze_youtube_reference(reference=idea.reference, niche=idea.niche, language="pt-BR")
    add_cost(job, r)
    analysis = r.data["analysis"]
    idea.reference = {**(idea.reference or {}), "analysis": analysis, "analyzed_at": utcnow().isoformat(), "analysis_is_mock": r.is_mock}
    job.result = {"idea_id": str(idea.id), "analysis": analysis}
    db.flush()
