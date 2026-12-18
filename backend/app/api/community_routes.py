"""Comunidade: feed, publicações, visualizações, curtidas, comentários, compartilhamentos, perfis e seguidores.

Nenhuma rota daqui consome créditos. Todas exigem autenticação; permissões são checadas no backend.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import current_user
from app.core.ratelimit import client_ip
from app.models import (
    CommunityCategory,
    CommunityComment,
    CommunityCommentLike,
    CommunityFollow,
    CommunityLike,
    CommunityPost,
    User,
    UserProfile,
    VideoAsset,
)
from app.providers import registry
from app.schemas import (
    AuthorOut,
    CategoryOut,
    CommentIn,
    CommentOut,
    PostOut,
    PostPublishIn,
    PostUpdateIn,
    PublicProfileOut,
    ReportIn,
    ShareIn,
    ViewIn,
)
from app.services import audit, community as svc

router = APIRouter(prefix="/community", tags=["community"])


def _actions(user: User = Depends(current_user)) -> User:
    svc.rate_check(user, "actions", get_settings().COMMUNITY_ACTIONS_PER_MINUTE)
    return user


# ---------------------------------------------------------------- serialização em lote (sem N+1)
def _authors(db: Session, user_ids) -> dict:
    ids = set(user_ids)
    if not ids:
        return {}
    rows = db.scalars(select(UserProfile).where(UserProfile.user_id.in_(ids)))
    return {p.user_id: AuthorOut(id=p.user_id, name=p.name, username=p.username, avatar_url=p.avatar_url) for p in rows}


def _unknown(uid) -> AuthorOut:
    return AuthorOut(id=uid, name="Usuário", username=None, avatar_url=None)


def serialize_posts(db: Session, posts: list[CommunityPost], viewer: User) -> list[PostOut]:
    if not posts:
        return []
    ids = [p.id for p in posts]
    authors = _authors(db, [p.user_id for p in posts])
    liked = set(db.scalars(select(CommunityLike.post_id).where(CommunityLike.user_id == viewer.id, CommunityLike.post_id.in_(ids))))
    cats = {c.id: c for c in db.scalars(select(CommunityCategory))}
    asset_ids = {p.asset_id for p in posts} | {p.thumbnail_asset_id for p in posts if p.thumbnail_asset_id}
    assets = {a.id: a for a in db.scalars(select(VideoAsset).where(VideoAsset.id.in_(asset_ids)))}
    storage = registry.get_storage()
    ttl = get_settings().SIGNED_URL_TTL_SECONDS
    out = []
    for p in posts:
        a = assets.get(p.asset_id)
        t = assets.get(p.thumbnail_asset_id) if p.thumbnail_asset_id else None
        cat = cats.get(p.category_id) if p.category_id else None
        owner = p.user_id == viewer.id
        out.append(PostOut(
            id=p.id, project_id=p.project_id if owner else None, asset_id=p.asset_id if owner else None, title=p.title, description=p.description, kind=p.kind,
            visibility=p.visibility, status=p.status, category=CategoryOut.model_validate(cat) if cat else None,
            author=authors.get(p.user_id) or _unknown(p.user_id), created_at=p.created_at,
            view_count=p.view_count, like_count=p.like_count, comment_count=p.comment_count, share_count=p.share_count,
            liked_by_me=p.id in liked, is_owner=owner,
            video_url=storage.signed_url(a.storage_key, ttl) if a and p.status == "active" else None,
            thumbnail_url=storage.signed_url(t.storage_key, ttl) if t and p.status == "active" else None,
            duration_seconds=a.duration_seconds if a else None, is_mock=bool(a and a.is_mock),
        ))
    return out


def serialize_comments(db: Session, comments: list[CommunityComment], viewer: User) -> list[CommentOut]:
    if not comments:
        return []
    authors = _authors(db, [c.user_id for c in comments])
    liked = set(db.scalars(select(CommunityCommentLike.comment_id).where(
        CommunityCommentLike.user_id == viewer.id, CommunityCommentLike.comment_id.in_([c.id for c in comments]))))
    out = []
    for c in comments:
        deleted = c.deleted_at is not None
        out.append(CommentOut(
            id=c.id, post_id=c.post_id, parent_id=c.parent_id,
            body="" if deleted else c.body,
            author=_unknown(c.user_id) if deleted else (authors.get(c.user_id) or _unknown(c.user_id)),
            created_at=c.created_at, like_count=c.like_count, reply_count=c.reply_count,
            liked_by_me=c.id in liked, is_owner=c.user_id == viewer.id and not deleted, deleted=deleted,
        ))
    return out


# ---------------------------------------------------------------- categorias e feed
@router.get("/categories", response_model=list[CategoryOut])
def categories(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return [c for c in svc.ensure_categories(db) if c.active]


@router.get("/feed")
def feed(filter: str = Query("for_you", pattern="^(" + "|".join(svc.FEED_FILTERS) + ")$"),
         limit: int = Query(12, ge=1, le=30), offset: int = Query(0, ge=0, le=5000),
         user: User = Depends(current_user), db: Session = Depends(get_db)):
    posts = svc.feed(db, user, filter, limit + 1, offset)
    has_more = len(posts) > limit
    return {"items": serialize_posts(db, posts[:limit], user), "next_offset": offset + limit if has_more else None}


# ---------------------------------------------------------------- publicações
@router.post("/posts", response_model=PostOut, status_code=201)
def publish(data: PostPublishIn, user: User = Depends(_actions), db: Session = Depends(get_db)):
    post = svc.publish(db, user, project_id=data.project_id, asset_id=data.asset_id, title=data.title,
                       description=data.description, category=data.category,
                       thumbnail_asset_id=data.thumbnail_asset_id, visibility=data.visibility)
    return serialize_posts(db, [post], user)[0]


@router.get("/posts/mine")
def my_posts(project_id: uuid.UUID | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(CommunityPost).where(CommunityPost.user_id == user.id)
    if project_id:
        q = q.where(CommunityPost.project_id == project_id)
    posts = list(db.scalars(q.order_by(CommunityPost.created_at.desc()).limit(200)))
    return {"items": serialize_posts(db, posts, user)}


@router.get("/posts/{post_id}", response_model=PostOut)
def get_post(post_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return serialize_posts(db, [svc.get_visible_post(db, post_id, user)], user)[0]


@router.patch("/posts/{post_id}", response_model=PostOut)
def update_post(post_id: uuid.UUID, data: PostUpdateIn, user: User = Depends(_actions), db: Session = Depends(get_db)):
    post = svc.get_owned_post(db, post_id, user)
    if post.status != "active":
        raise HTTPException(409, "Publicação removida pela moderação não pode ser editada")
    values = data.model_dump(exclude_unset=True)
    if values.get("title") is not None:
        title = svc.clean_text(values["title"], 120)
        if len(title) < 3:
            raise HTTPException(422, "Título deve ter ao menos 3 caracteres")
        post.title = title
    if values.get("description") is not None:
        post.description = svc.clean_text(values["description"], 2000)
    if "category" in values:
        cat = svc.category_by_slug(db, values["category"])
        post.category_id = cat.id if cat else None
    if values.get("visibility"):
        post.visibility = values["visibility"]
    db.commit()
    return serialize_posts(db, [post], user)[0]


@router.delete("/posts/{post_id}", status_code=204)
def delete_post(post_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Autor: remove a publicação (o arquivo do projeto privado é preservado). Admin: remove por moderação."""
    post = db.get(CommunityPost, post_id)
    if not post:
        raise HTTPException(404, "Publicação não encontrada")
    if post.user_id == user.id:
        if post.status == "removed":  # preserva a evidência da moderação (e as denúncias ligadas a ela)
            raise HTTPException(409, "Esta publicação foi removida pela moderação e não pode ser excluída.")
        db.delete(post)
    elif user.role == "admin":
        post.status = "removed"
        post.removed_reason = "Removida pela moderação"
        audit.audit(db, actor_id=user.id, action="community.post_remove", target_type="community_post", target_id=post.id,
                    reason="moderação", ip=client_ip(request))
    else:
        raise HTTPException(404, "Publicação não encontrada")
    db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------- interações
@router.post("/posts/{post_id}/view")
def view(post_id: uuid.UUID, data: ViewIn, request: Request, user: User = Depends(_actions), db: Session = Depends(get_db)):
    post = svc.get_visible_post(db, post_id, user)
    counted = svc.register_view(db, user, post, data.watched_seconds, request.headers.get("user-agent", ""))
    db.refresh(post)
    return {"counted": counted, "view_count": post.view_count}


@router.post("/posts/{post_id}/like")
def like(post_id: uuid.UUID, user: User = Depends(_actions), db: Session = Depends(get_db)):
    post = svc.get_interactable_post(db, post_id, user)
    svc.like(db, user, post)
    db.refresh(post)
    return {"liked": True, "like_count": post.like_count}


@router.delete("/posts/{post_id}/like")
def unlike(post_id: uuid.UUID, user: User = Depends(_actions), db: Session = Depends(get_db)):
    post = svc.get_visible_post(db, post_id, user)
    svc.unlike(db, user, post)
    db.refresh(post)
    return {"liked": False, "like_count": post.like_count}


@router.post("/posts/{post_id}/share")
def share(post_id: uuid.UUID, data: ShareIn, user: User = Depends(_actions), db: Session = Depends(get_db)):
    post = svc.get_interactable_post(db, post_id, user)
    counted = svc.share(db, user, post, data.channel)
    db.refresh(post)
    return {"counted": counted, "share_count": post.share_count,
            "url": f"{get_settings().FRONTEND_URL.rstrip('/')}/app/comunidade/post/{post.id}"}


# ---------------------------------------------------------------- comentários
@router.get("/posts/{post_id}/comments")
def comments(post_id: uuid.UUID, limit: int = Query(20, ge=1, le=200), offset: int = Query(0, ge=0),
             user: User = Depends(current_user), db: Session = Depends(get_db)):
    post = svc.get_visible_post(db, post_id, user)
    q = select(CommunityComment).where(CommunityComment.post_id == post.id, CommunityComment.parent_id.is_(None),
                                       CommunityComment.status == "active")
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = list(db.scalars(q.order_by(CommunityComment.created_at.desc(), CommunityComment.id).limit(limit).offset(offset)))
    return {"items": serialize_comments(db, rows, user), "total": total}


@router.get("/comments/{comment_id}/replies")
def replies(comment_id: uuid.UUID, limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0),
            user: User = Depends(current_user), db: Session = Depends(get_db)):
    parent = db.get(CommunityComment, comment_id)
    if not parent:
        raise HTTPException(404, "Comentário não encontrado")
    svc.get_visible_post(db, parent.post_id, user)
    q = select(CommunityComment).where(CommunityComment.parent_id == parent.id, CommunityComment.status == "active")
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = list(db.scalars(q.order_by(CommunityComment.created_at, CommunityComment.id).limit(limit).offset(offset)))
    return {"items": serialize_comments(db, rows, user), "total": total}


@router.post("/posts/{post_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(post_id: uuid.UUID, data: CommentIn, user: User = Depends(_actions), db: Session = Depends(get_db)):
    post = svc.get_interactable_post(db, post_id, user)
    c = svc.add_comment(db, user, post, data.body, data.parent_id)
    return serialize_comments(db, [c], user)[0]


def _comment(db: Session, comment_id: uuid.UUID, user: User) -> CommunityComment:
    c = db.get(CommunityComment, comment_id)
    if not c or c.status != "active":
        raise HTTPException(404, "Comentário não encontrado")
    svc.get_visible_post(db, c.post_id, user)
    return c


@router.delete("/comments/{comment_id}", status_code=204)
def delete_comment(comment_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _comment(db, comment_id, user)
    is_mod = c.user_id != user.id and user.role == "admin"
    svc.delete_comment(db, user, c)
    if is_mod:
        audit.audit(db, actor_id=user.id, action="community.comment_remove", target_type="community_comment",
                    target_id=c.id, reason="moderação", ip=client_ip(request))
        db.commit()
    return Response(status_code=204)


@router.post("/comments/{comment_id}/like", status_code=204)
def like_comment(comment_id: uuid.UUID, user: User = Depends(_actions), db: Session = Depends(get_db)):
    c = _comment(db, comment_id, user)
    if c.deleted_at:
        raise HTTPException(409, "Comentário excluído")
    svc.like_comment(db, user, c, True)
    return Response(status_code=204)


@router.delete("/comments/{comment_id}/like", status_code=204)
def unlike_comment(comment_id: uuid.UUID, user: User = Depends(_actions), db: Session = Depends(get_db)):
    svc.like_comment(db, user, _comment(db, comment_id, user), False)
    return Response(status_code=204)


@router.post("/reports", status_code=204)
def report(data: ReportIn, user: User = Depends(_actions), db: Session = Depends(get_db)):
    svc.report(db, user, data.target_type, data.target_id, data.reason, data.details)
    return Response(status_code=204)


# ---------------------------------------------------------------- perfis e seguidores
def _profile_user(db: Session, username: str) -> tuple[UserProfile, User]:
    prof = db.scalar(select(UserProfile).where(UserProfile.username == username.lower()))
    user = db.get(User, prof.user_id) if prof else None
    if not prof or not user or user.is_blocked:
        raise HTTPException(404, "Perfil não encontrado")
    return prof, user


@router.get("/profiles/{username}", response_model=PublicProfileOut)
def profile(username: str, viewer: User = Depends(current_user), db: Session = Depends(get_db)):
    prof, user = _profile_user(db, username)
    stats = svc.profile_stats(db, user.id)
    following = db.scalar(select(CommunityFollow.id).where(CommunityFollow.follower_id == viewer.id,
                                                           CommunityFollow.followee_id == user.id)) is not None
    return PublicProfileOut(id=user.id, name=prof.name, username=prof.username, avatar_url=prof.avatar_url, bio=prof.bio,
                            joined_at=user.created_at, is_public=prof.is_public, is_me=viewer.id == user.id,
                            is_following=following, **stats)


@router.get("/profiles/{username}/posts")
def profile_posts(username: str, limit: int = Query(12, ge=1, le=30), offset: int = Query(0, ge=0),
                  viewer: User = Depends(current_user), db: Session = Depends(get_db)):
    prof, user = _profile_user(db, username)
    if not prof.is_public and viewer.id != user.id:
        return {"items": [], "next_offset": None, "private": True}
    q = select(CommunityPost).where(CommunityPost.user_id == user.id, CommunityPost.status == "active")
    if viewer.id != user.id:
        q = q.where(CommunityPost.visibility == "public")
    posts = list(db.scalars(q.order_by(CommunityPost.created_at.desc()).limit(limit + 1).offset(offset)))
    has_more = len(posts) > limit
    return {"items": serialize_posts(db, posts[:limit], viewer), "next_offset": offset + limit if has_more else None,
            "private": False}


@router.post("/profiles/{username}/follow")
def follow(username: str, viewer: User = Depends(_actions), db: Session = Depends(get_db)):
    _, user = _profile_user(db, username)
    svc.follow(db, viewer, user, True)
    return {"following": True, "followers": svc.profile_stats(db, user.id)["followers"]}


@router.delete("/profiles/{username}/follow")
def unfollow(username: str, viewer: User = Depends(_actions), db: Session = Depends(get_db)):
    _, user = _profile_user(db, username)
    svc.follow(db, viewer, user, False)
    return {"following": False, "followers": svc.profile_stats(db, user.id)["followers"]}
