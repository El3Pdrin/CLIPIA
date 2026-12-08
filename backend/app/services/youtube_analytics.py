"""Estúdio YouTube — Analytics dos canais.

- Métricas privadas (visualizações diárias, tempo de exibição, inscritos ganhos/perdidos, retenção, receita) vêm
  exclusivamente da YouTube Analytics API, com autorização do proprietário (escopo yt-analytics.readonly).
- Receita só com o escopo yt-analytics-monetary.readonly e quando o Google liberar para o canal.
- A Data API é usada apenas para dados públicos (inscritos totais, títulos, catálogo de envios).
- Nunca há números estimados ou fictícios: métrica sem fonte aparece como indisponível.
"""
import logging
import uuid
from datetime import date, datetime, timedelta

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import NotFound, UserInputError
from app.models import (
    YoutubeAnalyticsSnapshot,
    YoutubeChannel,
    YoutubePublication,
    YoutubeVideoMetric,
    utcnow,
)
from app.services import youtube as yt

log = logging.getLogger(__name__)

REPORTS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
PLAYLIST_ITEMS_URL = "https://www.googleapis.com/youtube/v3/playlistItems"
PERIODS = {"7": 7, "28": 28, "90": 90, "365": 365}
WINDOW_DAYS = 365
MAX_CUSTOM_DAYS = 730
SYNC_INTERVAL = timedelta(hours=12)
CATALOG_MAX = 200
DAILY_METRICS = "views,estimatedMinutesWatched,averageViewDuration,subscribersGained,subscribersLost,likes"
VIDEO_METRICS = "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments,subscribersGained"
SOURCES = {
    "analytics": "YouTube Analytics API (autorização do proprietário do canal)",
    "data": "YouTube Data API (dados públicos do canal)",
    "clipia": "Fila de Publicação da CLIPIA",
}
LAG_NOTE = "O YouTube Analytics costuma consolidar os dados com atraso de até 2 a 3 dias."


class Forbidden(Exception):
    def __init__(self, reason: str = ""):
        super().__init__(reason)
        self.reason = reason


# ---------- HTTP (isolado para testes) ----------
def _api(url: str, params: dict, token: str) -> dict:
    try:
        r = yt._get(url, params, token)
    except httpx.HTTPError as e:
        raise yt.GoogleApiError("Não foi possível falar com o YouTube") from e
    if r.status_code == 401:
        raise yt.GoogleAuthError("unauthorized")
    if r.status_code == 403:
        try:
            errs = r.json().get("error", {}).get("errors", [])
            reason = errs[0].get("reason", "") if errs else ""
        except Exception:  # noqa: BLE001
            reason = ""
        raise Forbidden(reason)
    if r.status_code != 200:
        raise yt.GoogleApiError(f"YouTube API HTTP {r.status_code}")
    return r.json()


def _report(token: str, channel: str, start: date, end: date, metrics: str, **extra) -> list[dict]:
    body = _api(REPORTS_URL, {"ids": f"channel=={channel}", "startDate": start.isoformat(), "endDate": end.isoformat(),
                              "metrics": metrics, **extra}, token)
    cols = [c["name"] for c in body.get("columnHeaders", [])]
    return [dict(zip(cols, row, strict=False)) for row in body.get("rows") or []]


def _int(v):
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _float(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _dt(v) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None


# ---------- sincronização ----------
def sync_channel(db: Session, ch: YoutubeChannel) -> YoutubeChannel:
    """Busca as métricas na API oficial e grava snapshots. Falhas ficam registradas no canal, sem inventar dados."""
    yt.ensure_available()
    if not yt.has_scope(db, ch, yt.SCOPE_ANALYTICS):
        ch.analytics_status, ch.analytics_error = "not_authorized", None
        return ch
    try:
        token = yt._access_token(db, ch)
        _sync(db, ch, token)
    except yt.GoogleAuthError:
        ch.analytics_status = "token_expired"
        ch.analytics_error = "A autorização do YouTube expirou ou foi revogada. Reconecte o canal."
        return ch
    except Forbidden:
        ch.analytics_status = "error"
        ch.analytics_error = "O Google não liberou as métricas deste canal para a conta autorizada."
        return ch
    except yt.GoogleApiError as e:
        log.warning("Falha ao sincronizar analytics do canal %s: %s", ch.id, e)
        ch.analytics_status = "error"
        ch.analytics_error = "Não foi possível sincronizar agora. Os dados exibidos são da última sincronização."
        return ch
    ch.analytics_status, ch.analytics_error, ch.analytics_synced_at = "ok", None, utcnow()
    return ch


def _sync(db: Session, ch: YoutubeChannel, token: str) -> None:
    end = utcnow().date()
    start = end - timedelta(days=WINDOW_DAYS - 1)
    rows = _report(token, ch.youtube_channel_id, start, end, DAILY_METRICS, dimensions="day", sort="day")
    revenue: dict[str, float] = {}
    ch.revenue_available = False
    if yt.has_scope(db, ch, yt.SCOPE_REVENUE):
        try:
            for r in _report(token, ch.youtube_channel_id, start, end, "estimatedRevenue", dimensions="day", sort="day"):
                revenue[r["day"]] = _float(r.get("estimatedRevenue"))
            ch.revenue_available = True
        except Forbidden:
            pass  # canal não monetizado ou sem permissão financeira: receita fica indisponível

    existing = {s.day: s for s in db.scalars(select(YoutubeAnalyticsSnapshot).where(
        YoutubeAnalyticsSnapshot.channel_id == ch.id, YoutubeAnalyticsSnapshot.day >= start))}
    now = utcnow()
    for r in rows:
        d = date.fromisoformat(r["day"])
        snap = existing.get(d) or YoutubeAnalyticsSnapshot(channel_id=ch.id, user_id=ch.user_id, day=d)
        snap.views = _int(r.get("views")) or 0
        snap.minutes_watched = _int(r.get("estimatedMinutesWatched")) or 0
        snap.average_view_duration = _float(r.get("averageViewDuration"))
        snap.subscribers_gained = _int(r.get("subscribersGained")) or 0
        snap.subscribers_lost = _int(r.get("subscribersLost")) or 0
        snap.likes = _int(r.get("likes"))
        snap.estimated_revenue = revenue.get(r["day"]) if ch.revenue_available else None
        snap.fetched_at = now
        if d not in existing:
            db.add(snap)

    meta: dict[str, dict] = {}
    by_period: dict[str, list[dict]] = {}
    for key, days in PERIODS.items():
        by_period[key] = _report(token, ch.youtube_channel_id, end - timedelta(days=days - 1), end, VIDEO_METRICS,
                                 dimensions="video", sort="-views", maxResults=50)
    catalog = _catalog(token, ch.youtube_channel_id)
    for item in catalog:
        meta[item["id"]] = item
    missing = [v for rows_ in by_period.values() for v in (r["video"] for r in rows_) if v not in meta]
    for i in range(0, len(missing), 50):
        chunk = list(dict.fromkeys(missing[i:i + 50]))
        body = _api(VIDEOS_URL, {"part": "snippet", "id": ",".join(chunk), "maxResults": 50}, token)
        for it in body.get("items", []):
            meta[it["id"]] = _video_meta(it["id"], it.get("snippet", {}))

    db.execute(delete(YoutubeVideoMetric).where(YoutubeVideoMetric.channel_id == ch.id))
    for key, rows_ in by_period.items():
        for r in rows_:
            m = meta.get(r["video"], {})
            db.add(YoutubeVideoMetric(
                channel_id=ch.id, user_id=ch.user_id, youtube_video_id=r["video"][:32], period=key, title=(m.get("title") or "")[:200],
                thumbnail_url=m.get("thumbnail_url"), published_at=m.get("published_at"), views=_int(r.get("views")),
                minutes_watched=_int(r.get("estimatedMinutesWatched")), average_view_duration=_float(r.get("averageViewDuration")),
                average_view_percentage=_float(r.get("averageViewPercentage")), likes=_int(r.get("likes")),
                comments=_int(r.get("comments")), subscribers_gained=_int(r.get("subscribersGained")), fetched_at=now))
    for item in catalog:
        db.add(YoutubeVideoMetric(channel_id=ch.id, user_id=ch.user_id, youtube_video_id=item["id"][:32], period="catalog",
                                  title=(item.get("title") or "")[:200], thumbnail_url=item.get("thumbnail_url"),
                                  published_at=item.get("published_at"), fetched_at=now))
    db.flush()


def _video_meta(vid: str, sn: dict) -> dict:
    thumbs = sn.get("thumbnails", {})
    return {"id": vid, "title": sn.get("title") or "", "published_at": _dt(sn.get("publishedAt")),
            "thumbnail_url": next((thumbs[k]["url"] for k in ("medium", "high", "default") if k in thumbs), None)}


def _catalog(token: str, channel: str) -> list[dict]:
    """Envios recentes do canal (playlist de uploads, Data API)."""
    body = _api(CHANNELS_URL, {"part": "contentDetails", "id": channel}, token)
    items = body.get("items", [])
    uploads = items[0].get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads") if items else None
    if not uploads:
        return []
    out, page = [], None
    while len(out) < CATALOG_MAX:
        params = {"part": "snippet,contentDetails", "playlistId": uploads, "maxResults": 50}
        if page:
            params["pageToken"] = page
        body = _api(PLAYLIST_ITEMS_URL, params, token)
        for it in body.get("items", []):
            sn = it.get("snippet", {})
            vid = it.get("contentDetails", {}).get("videoId") or sn.get("resourceId", {}).get("videoId")
            if vid:
                m = _video_meta(vid, sn)
                m["published_at"] = _dt(it.get("contentDetails", {}).get("videoPublishedAt")) or m["published_at"]
                out.append(m)
        page = body.get("nextPageToken")
        if not page:
            break
    return out[:CATALOG_MAX]


def sync_due() -> int:
    from app.core.db import SessionLocal

    if not yt.status()["available"]:
        return 0
    with SessionLocal() as db:
        ids = list(db.scalars(select(YoutubeChannel.id).where(
            YoutubeChannel.status == "active",
            (YoutubeChannel.analytics_synced_at.is_(None)) | (YoutubeChannel.analytics_synced_at < utcnow() - SYNC_INTERVAL))
            .limit(100)))
    n = 0
    for cid in ids:
        with SessionLocal() as db:
            ch = db.get(YoutubeChannel, cid)
            if ch is None or not yt.has_scope(db, ch, yt.SCOPE_ANALYTICS):
                continue
            sync_channel(db, ch)
            db.commit()
            n += 1
    return n


# ---------- leitura ----------
def resolve_range(period: str, start: date | None, end: date | None) -> tuple[date, date, str]:
    today = utcnow().date()
    if period in PERIODS:
        return today - timedelta(days=PERIODS[period] - 1), today, period
    if period != "custom" or not start or not end:
        raise UserInputError("Escolha um período válido.", code="periodo")
    if start > end:
        raise UserInputError("A data inicial deve ser anterior à final.", code="periodo")
    if end > today:
        raise UserInputError("A data final não pode estar no futuro.", code="periodo")
    if (end - start).days + 1 > MAX_CUSTOM_DAYS:
        raise UserInputError(f"O período personalizado pode ter até {MAX_CUSTOM_DAYS} dias.", code="periodo")
    return start, end, "custom"


def _pick_channel(db: Session, user_id, channel_id: uuid.UUID | None) -> YoutubeChannel | None:
    if channel_id:
        return yt.get_owned(db, user_id, channel_id)
    return db.scalar(select(YoutubeChannel).where(YoutubeChannel.user_id == user_id, YoutubeChannel.status != "disconnected")
                     .order_by(YoutubeChannel.is_default.desc(), YoutubeChannel.created_at).limit(1))


def _totals(rows: list[YoutubeAnalyticsSnapshot], revenue: bool) -> dict:
    views = sum(r.views for r in rows)
    minutes = sum(r.minutes_watched for r in rows)
    gained = sum(r.subscribers_gained for r in rows)
    lost = sum(r.subscribers_lost for r in rows)
    rev = [r.estimated_revenue for r in rows if r.estimated_revenue is not None]
    return {"views": views, "minutes_watched": minutes, "average_view_duration": round(minutes * 60 / views, 1) if views else None,
            "subscribers_gained": gained, "subscribers_lost": lost, "subscribers_net": gained - lost,
            "estimated_revenue": round(sum(rev), 2) if revenue and rev else None}


def _bucket_key(d: date, mode: str) -> str:
    if mode == "month":
        return d.strftime("%Y-%m")
    return (d - timedelta(days=d.weekday())).isoformat()


def channel_report(db: Session, user, channel_id: uuid.UUID | None, period: str, start: date | None, end: date | None) -> dict:
    start, end, period = resolve_range(period, start, end)
    channels = list(db.scalars(select(YoutubeChannel).where(YoutubeChannel.user_id == user.id, YoutubeChannel.status != "disconnected")
                               .order_by(YoutubeChannel.is_default.desc(), YoutubeChannel.created_at)))
    google = yt.status()
    base = {"period": period, "start": start.isoformat(), "end": end.isoformat(), "google": google, "sources": SOURCES,
            "lag_note": LAG_NOTE,
            "channels": [{"id": str(c.id), "title": c.title, "thumbnail_url": c.thumbnail_url, "status": c.status,
                          "analytics_status": c.analytics_status if yt.has_scope(db, c, yt.SCOPE_ANALYTICS) else "not_authorized",
                          "analytics_synced_at": c.analytics_synced_at.isoformat() if c.analytics_synced_at else None} for c in channels]}
    ch = _pick_channel(db, user.id, channel_id)
    if ch is None:
        return {**base, "channel": None, "state": "no_channel"}
    authorized = yt.has_scope(db, ch, yt.SCOPE_ANALYTICS)
    channel = {"id": str(ch.id), "title": ch.title, "thumbnail_url": ch.thumbnail_url, "status": ch.status,
               "subscriber_count": None if ch.hidden_subscriber_count else ch.subscriber_count,
               "hidden_subscriber_count": ch.hidden_subscriber_count, "video_count": ch.video_count, "view_count": ch.view_count,
               "public_synced_at": ch.last_synced_at.isoformat() if ch.last_synced_at else None,
               "analytics_authorized": authorized, "revenue_authorized": yt.has_scope(db, ch, yt.SCOPE_REVENUE),
               "revenue_available": ch.revenue_available, "analytics_status": ch.analytics_status if authorized else "not_authorized",
               "analytics_error": ch.analytics_error, "analytics_synced_at": ch.analytics_synced_at.isoformat() if ch.analytics_synced_at else None}
    rows = list(db.scalars(select(YoutubeAnalyticsSnapshot).where(
        YoutubeAnalyticsSnapshot.channel_id == ch.id, YoutubeAnalyticsSnapshot.day >= start, YoutubeAnalyticsSnapshot.day <= end)
        .order_by(YoutubeAnalyticsSnapshot.day)))
    has_any = db.scalar(select(YoutubeAnalyticsSnapshot.id).where(YoutubeAnalyticsSnapshot.channel_id == ch.id).limit(1)) is not None
    unavailable = []
    if not authorized:
        unavailable.append({"metric": "analytics", "reason": "Autorize o acesso ao YouTube Analytics para ver visualizações, tempo de exibição e inscritos por período."})
    if not ch.revenue_available:
        unavailable.append({"metric": "estimated_revenue", "reason": "Receita estimada indisponível: exige autorização financeira e canal monetizado no YouTube."})
    if ch.hidden_subscriber_count:
        unavailable.append({"metric": "subscriber_count", "reason": "O canal oculta o total de inscritos."})
    unavailable.append({"metric": "retention", "reason": "A retenção é exibida por vídeo, ao selecionar um vídeo."})

    state = "ok" if has_any else ("not_authorized" if not authorized else "waiting_sync")
    if not has_any:
        return {**base, "channel": channel, "state": state, "unavailable": unavailable, "summary": None, "previous": None,
                "series": [], "buckets": [], "videos": [], "videos_note": None, "publications": _publications(db, ch, end)}

    by_day = {r.day: r for r in rows}
    synced_until = ch.analytics_synced_at.date() if ch.analytics_synced_at else end
    window_start = synced_until - timedelta(days=WINDOW_DAYS - 1)
    series, d = [], start
    while d <= end:
        r = by_day.get(d)
        covered = window_start <= d <= synced_until
        series.append({"day": d.isoformat(),
                       "views": r.views if r else (0 if covered else None),
                       "minutes_watched": r.minutes_watched if r else (0 if covered else None),
                       "subscribers_gained": r.subscribers_gained if r else (0 if covered else None),
                       "subscribers_lost": r.subscribers_lost if r else (0 if covered else None),
                       "estimated_revenue": r.estimated_revenue if r else None})
        d += timedelta(days=1)

    length = (end - start).days + 1
    prev_rows = list(db.scalars(select(YoutubeAnalyticsSnapshot).where(
        YoutubeAnalyticsSnapshot.channel_id == ch.id, YoutubeAnalyticsSnapshot.day >= start - timedelta(days=length),
        YoutubeAnalyticsSnapshot.day < start)))
    prev_covered = start - timedelta(days=length) >= window_start
    mode = "month" if length > 120 else "week"
    buckets: dict[str, dict] = {}
    for r in rows:
        b = buckets.setdefault(_bucket_key(r.day, mode), {"key": _bucket_key(r.day, mode), "views": 0, "minutes_watched": 0, "subscribers_net": 0})
        b["views"] += r.views
        b["minutes_watched"] += r.minutes_watched
        b["subscribers_net"] += r.subscribers_gained - r.subscribers_lost

    videos, note = [], None
    if period in PERIODS:
        vm = db.scalars(select(YoutubeVideoMetric).where(YoutubeVideoMetric.channel_id == ch.id, YoutubeVideoMetric.period == period)
                        .order_by(YoutubeVideoMetric.views.desc()).limit(50))
        videos = [_video_out(v) for v in vm]
    else:
        note = "O desempenho por vídeo está disponível nos períodos de 7, 28, 90 e 365 dias."

    return {**base, "channel": channel, "state": state, "unavailable": unavailable, "summary": _totals(rows, ch.revenue_available),
            "previous": _totals(prev_rows, ch.revenue_available) if prev_rows and prev_covered else None,
            "series": series, "bucket_mode": mode, "buckets": sorted(buckets.values(), key=lambda b: b["key"]),
            "videos": videos, "videos_note": note, "publications": _publications(db, ch, end)}


def _video_out(v: YoutubeVideoMetric) -> dict:
    return {"youtube_video_id": v.youtube_video_id, "title": v.title, "thumbnail_url": v.thumbnail_url,
            "published_at": v.published_at.isoformat() if v.published_at else None, "views": v.views, "minutes_watched": v.minutes_watched,
            "average_view_duration": v.average_view_duration, "average_view_percentage": v.average_view_percentage,
            "likes": v.likes, "comments": v.comments, "subscribers_gained": v.subscribers_gained,
            "url": f"https://www.youtube.com/watch?v={v.youtube_video_id}"}


def _publications(db: Session, ch: YoutubeChannel, end: date) -> dict:
    """Histórico de publicações por mês (12 meses): catálogo público do canal + envios feitos pela CLIPIA."""
    first = date(end.year - 1, end.month, 1)
    months = []
    y, m = first.year, first.month
    for _ in range(13):
        months.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    counts = {k: {"month": k, "total": 0, "clipia": 0} for k in months}
    catalog = list(db.scalars(select(YoutubeVideoMetric).where(YoutubeVideoMetric.channel_id == ch.id, YoutubeVideoMetric.period == "catalog")))
    clipia = {p.youtube_video_id: p for p in db.scalars(select(YoutubePublication).where(
        YoutubePublication.channel_id == ch.id, YoutubePublication.status == "published", YoutubePublication.youtube_video_id.is_not(None)))}
    seen = set()
    for v in catalog:
        if v.published_at:
            k = v.published_at.strftime("%Y-%m")
            if k in counts:
                counts[k]["total"] += 1
                if v.youtube_video_id in clipia:
                    counts[k]["clipia"] += 1
            seen.add(v.youtube_video_id)
    for vid, p in clipia.items():
        if vid not in seen and p.published_at:
            k = p.published_at.strftime("%Y-%m")
            if k in counts:
                counts[k]["total"] += 1
                counts[k]["clipia"] += 1
    return {"months": list(counts.values()), "catalog_size": len(catalog), "clipia_total": len(clipia),
            "catalog_available": bool(catalog)}


def video_report(db: Session, user, channel_id: uuid.UUID, video_id: str, period: str, start: date | None, end: date | None) -> dict:
    """Detalhe ao vivo de um vídeo: evolução diária e curva de retenção (quando o YouTube disponibiliza)."""
    yt.ensure_available()
    start, end, period = resolve_range(period, start, end)
    ch = yt.get_owned(db, user.id, channel_id)
    known = db.scalar(select(YoutubeVideoMetric).where(YoutubeVideoMetric.channel_id == ch.id,
                                                       YoutubeVideoMetric.youtube_video_id == video_id).limit(1))
    if known is None:
        raise NotFound("Vídeo não encontrado neste canal")
    if not yt.has_scope(db, ch, yt.SCOPE_ANALYTICS):
        raise UserInputError("Autorize o acesso ao YouTube Analytics para ver o detalhe do vídeo.", code="nao_autorizado")
    try:
        token = yt._access_token(db, ch)
        daily = _report(token, ch.youtube_channel_id, start, end, "views,estimatedMinutesWatched,averageViewDuration",
                        dimensions="day", filters=f"video=={video_id}", sort="day")
        retention, retention_note = None, None
        try:
            ret = _report(token, ch.youtube_channel_id, start, end, "audienceWatchRatio,relativeRetentionPerformance",
                          dimensions="elapsedVideoTimeRatio", filters=f"video=={video_id}")
            retention = [{"position": _float(r.get("elapsedVideoTimeRatio")), "watch_ratio": _float(r.get("audienceWatchRatio")),
                          "relative": _float(r.get("relativeRetentionPerformance"))} for r in ret]
            if not retention:
                retention, retention_note = None, "O YouTube ainda não tem dados suficientes de retenção para este vídeo no período."
        except (Forbidden, yt.GoogleApiError):
            retention_note = "O YouTube não disponibilizou a retenção deste vídeo."
    except yt.GoogleAuthError:
        raise UserInputError("A autorização do YouTube expirou. Reconecte o canal.", code="reconectar") from None
    except Forbidden:
        raise UserInputError("O Google não liberou as métricas deste vídeo.", code="google") from None
    except yt.GoogleApiError:
        raise UserInputError("O YouTube não respondeu agora. Tente novamente em instantes.", code="google") from None
    db.commit()  # token renovado
    return {"video": _video_out(known) | {"views": None}, "start": start.isoformat(), "end": end.isoformat(),
            "series": [{"day": r["day"], "views": _int(r.get("views")), "minutes_watched": _int(r.get("estimatedMinutesWatched")),
                        "average_view_duration": _float(r.get("averageViewDuration"))} for r in daily],
            "retention": retention, "retention_note": retention_note, "source": SOURCES["analytics"], "fetched_at": utcnow().isoformat()}
