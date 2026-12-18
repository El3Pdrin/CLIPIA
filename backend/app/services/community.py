"""Regras de negócio da comunidade. Nenhuma interação social consome créditos."""
import math
import re
import secrets
import time
import unicodedata
import uuid
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, object_session

from app.core.config import get_settings
from app.models import (
    CommunityCategory,
    CommunityComment,
    CommunityCommentLike,
    CommunityFollow,
    CommunityLike,
    CommunityPost,
    CommunityPostView,
    CommunityReport,
    CommunityShare,
    User,
    UserProfile,
    VideoAsset,
    VideoProject,
    utcnow,
)
from app.services.notifications import notify

DEFAULT_CATEGORIES = [
    ("video-3d", "Vídeos 3D"),
    ("clipes", "Cortes e clipes"),
    ("youtube", "Vídeos para YouTube"),
    ("humor", "Humor"),
    ("educacao", "Educação"),
    ("historias", "Histórias"),
    ("tecnologia", "Tecnologia"),
    ("outros", "Outros"),
]
USERNAME_RE = re.compile(r"^[a-z0-9_.]{3,30}$")
RESERVED_USERNAMES = {"admin", "administrador", "clipia", "suporte", "support", "api", "app", "me", "root", "sistema",
                      "moderacao", "moderador", "comunidade", "ajuda", "help", "null", "undefined"}
PUBLISHABLE_KINDS = ("render", "clip")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(value: str, max_len: int) -> str:
    """Remove caracteres de controle e espaços excedentes. HTML é escapado na renderização (React)."""
    value = _CONTROL.sub("", value or "").strip()
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value[:max_len]


# ---------------------------------------------------------------- usernames
def _slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "", s)[:20]
    return s if len(s) >= 3 else f"criador{s}"


def ensure_username(db: Session, profile: UserProfile) -> str:
    if profile.username:
        return profile.username
    base = _slug(profile.name)
    candidate = base if base not in RESERVED_USERNAMES else f"{base}1"
    for _ in range(10):
        if not db.scalar(select(UserProfile.id).where(UserProfile.username == candidate)):
            profile.username = candidate
            try:
                with db.begin_nested():
                    db.flush()
                return candidate
            except IntegrityError:
                profile.username = None
        candidate = f"{base}{secrets.randbelow(9000) + 1000}"
    profile.username = f"u{uuid.uuid4().hex[:12]}"
    db.flush()
    return profile.username


def validate_username(db: Session, profile: UserProfile, username: str) -> str:
    username = username.strip().lower()
    if not USERNAME_RE.fullmatch(username):
        raise HTTPException(422, "Nome de usuário deve ter 3 a 30 caracteres: letras minúsculas, números, '_' ou '.'")
    if username in RESERVED_USERNAMES:
        raise HTTPException(409, "Este nome de usuário não está disponível")
    other = db.scalar(select(UserProfile.id).where(UserProfile.username == username, UserProfile.id != profile.id))
    if other:
        raise HTTPException(409, "Este nome de usuário já está em uso")
    return username


# ---------------------------------------------------------------- categorias
def ensure_categories(db: Session) -> list[CommunityCategory]:
    cats = list(db.scalars(select(CommunityCategory).order_by(CommunityCategory.sort)))
    if cats:
        return cats
    for i, (slug, name) in enumerate(DEFAULT_CATEGORIES):
        db.add(CommunityCategory(slug=slug, name=name, sort=i))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    return list(db.scalars(select(CommunityCategory).order_by(CommunityCategory.sort)))


def category_by_slug(db: Session, slug: str | None) -> CommunityCategory | None:
    if not slug:
        return None
    ensure_categories(db)
    cat = db.scalar(select(CommunityCategory).where(CommunityCategory.slug == slug, CommunityCategory.active.is_(True)))
    if not cat:
        raise HTTPException(422, "Categoria inválida")
    return cat


# ---------------------------------------------------------------- acesso
def can_view_post(post: CommunityPost | None, viewer: User) -> bool:
    if not post:
        return False
    if post.user_id == viewer.id:
        return True
    if viewer.role == "admin":
        return True
    if post.status != "active" or post.visibility not in ("public", "unlisted"):
        return False
    # Autor bloqueado: o conteúdo some também pelo link direto, como já acontece no feed.
    author = object_session(post).get(User, post.user_id)
    return bool(author and not author.is_blocked)


def get_visible_post(db: Session, post_id: uuid.UUID, viewer: User) -> CommunityPost:
    post = db.get(CommunityPost, post_id)
    if not can_view_post(post, viewer):
        raise HTTPException(404, "Publicação não encontrada")
    return post


def get_interactable_post(db: Session, post_id: uuid.UUID, viewer: User) -> CommunityPost:
    post = get_visible_post(db, post_id, viewer)
    if post.status != "active":
        raise HTTPException(409, "Esta publicação foi removida")
    return post


def get_owned_post(db: Session, post_id: uuid.UUID, user: User) -> CommunityPost:
    post = db.get(CommunityPost, post_id)
    if not post or post.user_id != user.id:
        raise HTTPException(404, "Publicação não encontrada")
    return post


def rate_check(user: User, scope: str, limit: int) -> None:
    from app.core.ratelimit import hit

    if get_settings().RATE_LIMIT_ENABLED and not hit(f"community:{scope}:{user.id}", limit):
        raise HTTPException(429, "Muitas ações em pouco tempo. Aguarde um momento.")


def _window(hours: int) -> int:
    return int(time.time() // (max(hours, 1) * 3600))


def _bump(db: Session, model, row_id, column: str, delta: int) -> None:
    col = getattr(model, column)
    q = update(model).where(model.id == row_id)
    if delta < 0:
        q = q.where(col > 0)
    db.execute(q.values({column: col + delta}))


# ---------------------------------------------------------------- publicação
def publish(db: Session, user: User, *, project_id, asset_id, title: str, description: str, category: str | None,
            thumbnail_asset_id=None, visibility: str = "public") -> CommunityPost:
    project = db.get(VideoProject, project_id)
    if not project or project.user_id != user.id or project.deleted_at:
        raise HTTPException(404, "Projeto não encontrado")
    asset = db.get(VideoAsset, asset_id)
    if not asset or asset.user_id != user.id or asset.project_id != project.id:
        raise HTTPException(404, "Vídeo não encontrado neste projeto")
    if asset.kind not in PUBLISHABLE_KINDS or not asset.content_type.startswith("video/"):
        raise HTTPException(422, "Somente vídeos finalizados podem ser publicados")
    if thumbnail_asset_id:
        thumb = db.get(VideoAsset, thumbnail_asset_id)
        if not thumb or thumb.user_id != user.id or thumb.project_id != project.id or not thumb.content_type.startswith("image/"):
            raise HTTPException(422, "Thumbnail inválida")
    if db.scalar(select(CommunityPost.id).where(CommunityPost.asset_id == asset.id)):
        raise HTTPException(409, "Este vídeo já foi publicado")
    title = clean_text(title, 120)
    if len(title) < 3:
        raise HTTPException(422, "Título deve ter ao menos 3 caracteres")
    cat = category_by_slug(db, category)
    post = CommunityPost(user_id=user.id, project_id=project.id, asset_id=asset.id, kind=project.type,
                         thumbnail_asset_id=thumbnail_asset_id or project.thumbnail_asset_id,
                         category_id=cat.id if cat else None, title=title,
                         description=clean_text(description, 2000), visibility=visibility)
    if post.thumbnail_asset_id:
        t = db.get(VideoAsset, post.thumbnail_asset_id)
        if not t or t.user_id != user.id or not t.content_type.startswith("image/"):
            post.thumbnail_asset_id = None
    db.add(post)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Este vídeo já foi publicado") from None
    ensure_username(db, user.profile)
    notify(db, user.id, "post_published", "Publicação concluída", f'"{post.title}" está na comunidade.',
           f"/app/comunidade/post/{post.id}", dedupe_key=f"published:{post.id}")
    db.commit()
    return post


# ---------------------------------------------------------------- feed
FEED_FILTERS = ("for_you", "recent", "popular", "liked", "viewed", "3d", "clips", "youtube", "following")


def _public_feed_query():
    return (select(CommunityPost)
            .join(User, User.id == CommunityPost.user_id)
            .where(CommunityPost.status == "active", CommunityPost.visibility == "public", User.is_blocked.is_(False)))


def hot_score(post: CommunityPost, now, followed: bool, boost: float) -> float:
    """Pontuação simples e explicável: engajamento ponderado com decaimento por idade."""
    created = post.created_at if post.created_at.tzinfo else post.created_at.replace(tzinfo=now.tzinfo)
    age_h = max((now - created).total_seconds() / 3600, 0)
    engagement = post.like_count * 3 + post.comment_count * 4 + post.share_count * 5 + post.view_count * 0.2 + 1
    score = engagement / math.pow(age_h + 2, 1.5)
    return score * (boost if followed else 1.0)


def feed(db: Session, viewer: User, filter_: str, limit: int, offset: int) -> list[CommunityPost]:
    s = get_settings()
    q = _public_feed_query()
    if filter_ == "for_you":
        since = utcnow() - timedelta(days=s.COMMUNITY_FOR_YOU_DAYS)
        cands = list(db.scalars(q.where(CommunityPost.created_at >= since)
                                .order_by(CommunityPost.created_at.desc()).limit(s.COMMUNITY_FOR_YOU_CANDIDATES)))
        if len(cands) < offset + limit:  # completa com publicações mais antigas
            older = list(db.scalars(q.where(CommunityPost.created_at < since).order_by(CommunityPost.created_at.desc())
                                    .limit(offset + limit - len(cands))))
        else:
            older = []
        followed = set(db.scalars(select(CommunityFollow.followee_id).where(CommunityFollow.follower_id == viewer.id)))
        now = utcnow()
        cands.sort(key=lambda p: hot_score(p, now, p.user_id in followed, s.COMMUNITY_FOLLOW_BOOST), reverse=True)
        ranked = cands + older
        return ranked[offset:offset + limit]
    if filter_ == "following":
        q = q.where(CommunityPost.user_id.in_(select(CommunityFollow.followee_id).where(CommunityFollow.follower_id == viewer.id)))
    if filter_ == "3d":
        q = q.where(CommunityPost.kind == "stories")
    elif filter_ in ("clips", "youtube"):
        q = q.where(CommunityPost.kind == filter_)
    order = {
        "popular": ((CommunityPost.like_count + CommunityPost.comment_count + CommunityPost.share_count).desc(),),
        "liked": (CommunityPost.like_count.desc(),),
        "viewed": (CommunityPost.view_count.desc(),),
    }.get(filter_, ())
    q = q.order_by(*order, CommunityPost.created_at.desc(), CommunityPost.id.desc())
    return list(db.scalars(q.limit(limit).offset(offset)))


# ---------------------------------------------------------------- interações
def register_view(db: Session, viewer: User, post: CommunityPost, watched_seconds: float, user_agent: str) -> bool:
    """Retorna True se a visualização foi contabilizada. Regras em Settings.COMMUNITY_VIEW_*."""
    s = get_settings()
    if post.user_id == viewer.id or post.status != "active":
        return False
    ua = (user_agent or "").lower()
    if not ua or any(b in ua for b in ("bot", "crawler", "spider", "headless", "curl", "wget", "python-requests")):
        return False
    asset = db.get(VideoAsset, post.asset_id)
    duration = asset.duration_seconds if asset and asset.duration_seconds else None
    required = s.COMMUNITY_VIEW_MIN_SECONDS
    if duration:
        required = min(required, duration * s.COMMUNITY_VIEW_MIN_RATIO)
        if watched_seconds > duration + 5:
            return False
    if watched_seconds < required:
        return False
    try:
        with db.begin_nested():
            db.add(CommunityPostView(post_id=post.id, user_id=viewer.id, window=_window(s.COMMUNITY_VIEW_WINDOW_HOURS),
                                     watched_seconds=watched_seconds))
            db.flush()
    except IntegrityError:
        return False
    _bump(db, CommunityPost, post.id, "view_count", 1)
    db.commit()
    return True


def like(db: Session, user: User, post: CommunityPost) -> None:
    try:
        with db.begin_nested():
            db.add(CommunityLike(post_id=post.id, user_id=user.id))
            db.flush()
    except IntegrityError:
        return  # já curtido: idempotente
    _bump(db, CommunityPost, post.id, "like_count", 1)
    if post.user_id != user.id:
        notify(db, post.user_id, "like", "Nova curtida", f'{user.profile.name} curtiu "{post.title}".',
               f"/app/comunidade/post/{post.id}", dedupe_key=f"like:{post.id}:{user.id}")
    db.commit()


def unlike(db: Session, user: User, post: CommunityPost) -> None:
    row = db.scalar(select(CommunityLike).where(CommunityLike.post_id == post.id, CommunityLike.user_id == user.id))
    if row:
        db.delete(row)
        _bump(db, CommunityPost, post.id, "like_count", -1)
        db.commit()


def share(db: Session, user: User, post: CommunityPost, channel: str) -> bool:
    s = get_settings()
    try:
        with db.begin_nested():
            db.add(CommunityShare(post_id=post.id, user_id=user.id, channel=channel,
                                  window=_window(s.COMMUNITY_SHARE_WINDOW_HOURS)))
            db.flush()
    except IntegrityError:
        return False
    _bump(db, CommunityPost, post.id, "share_count", 1)
    db.commit()
    return True


def add_comment(db: Session, user: User, post: CommunityPost, body: str, parent_id=None) -> CommunityComment:
    rate_check(user, "comment", get_settings().COMMUNITY_COMMENTS_PER_MINUTE)
    body = clean_text(body, 2000)
    if not body:
        raise HTTPException(422, "Comentário vazio")
    parent = None
    if parent_id:
        parent = db.get(CommunityComment, parent_id)
        if not parent or parent.post_id != post.id or parent.deleted_at or parent.status != "active":
            raise HTTPException(404, "Comentário não encontrado")
        if parent.parent_id:  # respostas em um único nível
            parent = db.get(CommunityComment, parent.parent_id)
    c = CommunityComment(post_id=post.id, user_id=user.id, parent_id=parent.id if parent else None, body=body)
    db.add(c)
    db.flush()
    _bump(db, CommunityPost, post.id, "comment_count", 1)
    link = f"/app/comunidade/post/{post.id}"
    if parent:
        _bump(db, CommunityComment, parent.id, "reply_count", 1)
        if parent.user_id != user.id:
            notify(db, parent.user_id, "reply", "Nova resposta", f"{user.profile.name} respondeu seu comentário.", link,
                   dedupe_key=f"reply:{c.id}")
    if post.user_id != user.id and (not parent or parent.user_id != post.user_id):
        notify(db, post.user_id, "comment", "Novo comentário", f'{user.profile.name} comentou em "{post.title}".', link,
               dedupe_key=f"comment:{c.id}")
    db.commit()
    return c


def delete_comment(db: Session, actor: User, comment: CommunityComment) -> None:
    if comment.deleted_at:
        return
    if comment.user_id == actor.id:
        comment.deleted_at = utcnow()
    elif actor.role == "admin":
        comment.status = "removed"
        comment.deleted_at = utcnow()
    else:
        raise HTTPException(403, "Sem permissão para excluir este comentário")
    _bump(db, CommunityPost, comment.post_id, "comment_count", -1)
    if comment.parent_id:
        _bump(db, CommunityComment, comment.parent_id, "reply_count", -1)
    db.commit()


def like_comment(db: Session, user: User, comment: CommunityComment, on: bool) -> None:
    row = db.scalar(select(CommunityCommentLike).where(CommunityCommentLike.comment_id == comment.id,
                                                       CommunityCommentLike.user_id == user.id))
    if on and not row:
        try:
            with db.begin_nested():
                db.add(CommunityCommentLike(comment_id=comment.id, user_id=user.id))
                db.flush()
        except IntegrityError:
            return
        _bump(db, CommunityComment, comment.id, "like_count", 1)
    elif not on and row:
        db.delete(row)
        _bump(db, CommunityComment, comment.id, "like_count", -1)
    db.commit()


def follow(db: Session, user: User, target: User, on: bool) -> None:
    if target.id == user.id:
        raise HTTPException(422, "Você não pode seguir a si mesmo")
    row = db.scalar(select(CommunityFollow).where(CommunityFollow.follower_id == user.id,
                                                  CommunityFollow.followee_id == target.id))
    if on and not row:
        try:
            with db.begin_nested():
                db.add(CommunityFollow(follower_id=user.id, followee_id=target.id))
                db.flush()
        except IntegrityError:
            return
        username = ensure_username(db, user.profile)
        notify(db, target.id, "follow", "Novo seguidor", f"{user.profile.name} começou a seguir você.",
               f"/app/comunidade/perfil/{username}", dedupe_key=f"follow:{user.id}")
    elif not on and row:
        db.delete(row)
    db.commit()


def report(db: Session, user: User, target_type: str, target_id, reason: str, details: str | None) -> None:
    if target_type == "post":
        target = db.get(CommunityPost, target_id)
        ok = can_view_post(target, user)
    else:
        target = db.get(CommunityComment, target_id)
        ok = bool(target and not target.deleted_at and can_view_post(db.get(CommunityPost, target.post_id), user))
    if not ok:
        raise HTTPException(404, "Conteúdo não encontrado")
    try:
        with db.begin_nested():
            db.add(CommunityReport(reporter_id=user.id, target_type=target_type, target_id=target_id, reason=reason,
                                   details=clean_text(details or "", 1000) or None))
            db.flush()
    except IntegrityError:
        return  # denúncia já registrada por este usuário
    db.commit()


# ---------------------------------------------------------------- perfis
def profile_stats(db: Session, user_id) -> dict:
    followers = db.scalar(select(func.count()).select_from(CommunityFollow).where(CommunityFollow.followee_id == user_id))
    following = db.scalar(select(func.count()).select_from(CommunityFollow).where(CommunityFollow.follower_id == user_id))
    views, likes, posts = db.execute(
        select(func.coalesce(func.sum(CommunityPost.view_count), 0), func.coalesce(func.sum(CommunityPost.like_count), 0),
               func.count(CommunityPost.id))
        .where(CommunityPost.user_id == user_id, CommunityPost.status == "active", CommunityPost.visibility == "public")
    ).one()
    return {"followers": followers or 0, "following": following or 0, "views_received": int(views),
            "likes_received": int(likes), "posts": int(posts)}
