"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Eye, Flag, Heart, MessageCircle, MoreHorizontal, Pencil, Trash2 } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ConfirmDialog } from "@/components/confirm-dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { toast } from "@/components/ui/toast";
import { useDeletePost, useToggleLike } from "@/hooks/use-community";
import type { Post } from "@/lib/types";
import { cn } from "@/lib/utils";
import { UserAvatar } from "./user-avatar";
import { VideoPlayer } from "./video-player";
import { ShareButton } from "./share-button";
import { ReportDialog } from "./report-dialog";
import { EditPostDialog } from "./publish-dialog";
import { formatCompact, timeAgo } from "./time-ago";

const VIS_LABEL = { public: "Pública", unlisted: "Não listada", private: "Privada" } as const;

export function AuthorLink({ author, children, className }: { author: Post["author"]; children: React.ReactNode; className?: string }) {
  return author.username ? (
    <Link href={`/app/comunidade/perfil/${author.username}`} className={className}>
      {children}
    </Link>
  ) : (
    <span className={className}>{children}</span>
  );
}

export function PostActions({ post, onComment }: { post: Post; onComment?: () => void }) {
  const like = useToggleLike();
  return (
    <div className="flex items-center gap-1">
      <button
        type="button"
        onClick={() => like.mutate(post, { onError: (e) => toast.error("Não foi possível curtir", e.message) })}
        disabled={post.status !== "active"}
        aria-pressed={post.liked_by_me}
        aria-label={post.liked_by_me ? "Remover curtida" : "Curtir"}
        className={cn(
          "flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-sm transition-colors hover:bg-card-2 disabled:opacity-40",
          post.liked_by_me ? "text-magenta" : "text-fg-muted hover:text-fg",
        )}
      >
        <Heart key={String(post.liked_by_me)} className={cn("size-4", post.liked_by_me && "animate-pop fill-current")} />
        {formatCompact(post.like_count)}
      </button>
      {onComment ? (
        <button type="button" onClick={onComment} className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-sm text-fg-muted hover:bg-card-2 hover:text-fg" aria-label="Comentar">
          <MessageCircle className="size-4" /> {formatCompact(post.comment_count)}
        </button>
      ) : (
        <Link href={`/app/comunidade/post/${post.id}#comentarios`} className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-sm text-fg-muted hover:bg-card-2 hover:text-fg" aria-label="Comentar">
          <MessageCircle className="size-4" /> {formatCompact(post.comment_count)}
        </Link>
      )}
      <ShareButton post={post} />
      <span className="ml-auto flex items-center gap-1.5 px-2 text-xs text-fg-muted" title="Visualizações válidas">
        <Eye className="size-4" /> {formatCompact(post.view_count)}
      </span>
    </div>
  );
}

export function PostMenu({ post, afterDelete }: { post: Post; afterDelete?: () => void }) {
  const [report, setReport] = React.useState(false);
  const [edit, setEdit] = React.useState(false);
  const [confirm, setConfirm] = React.useState(false);
  const del = useDeletePost();
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <button type="button" className="rounded-lg p-1.5 text-fg-muted hover:bg-card-2 hover:text-fg" aria-label="Mais opções">
            <MoreHorizontal className="size-4" />
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent>
          {post.is_owner ? (
            <>
              <DropdownMenuItem onSelect={() => setEdit(true)} disabled={post.status !== "active"}>
                <Pencil /> Editar publicação
              </DropdownMenuItem>
              <DropdownMenuItem onSelect={() => setConfirm(true)}>
                <Trash2 /> Remover da comunidade
              </DropdownMenuItem>
            </>
          ) : (
            <DropdownMenuItem onSelect={() => setReport(true)}>
              <Flag /> Denunciar
            </DropdownMenuItem>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
      <ReportDialog target={report ? { type: "post", id: post.id } : null} onOpenChange={setReport} />
      {post.is_owner && <EditPostDialog post={post} open={edit} onOpenChange={setEdit} />}
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title="Remover da comunidade?"
        description="A publicação, suas curtidas e comentários serão removidos. O vídeo continua salvo no seu projeto privado."
        confirmLabel="Remover"
        destructive
        loading={del.isPending}
        onConfirm={() =>
          del.mutate(post.id, {
            onSuccess: () => {
              toast.success("Publicação removida");
              setConfirm(false);
              afterDelete?.();
            },
            onError: (e) => toast.error("Não foi possível remover", e.message),
          })
        }
      />
    </>
  );
}

export function PostCard({ post }: { post: Post }) {
  const router = useRouter();
  return (
    <Card className="overflow-hidden border-line-soft transition-[border-color,box-shadow] duration-300 hover:border-[#3a3a3a] hover:shadow-xl hover:shadow-black/40">
      <div className="flex items-center gap-3 p-4 pb-3">
        <AuthorLink author={post.author}>
          <UserAvatar name={post.author.name} url={post.author.avatar_url} />
        </AuthorLink>
        <div className="min-w-0 flex-1">
          <AuthorLink author={post.author} className="block truncate text-sm font-medium hover:underline">
            {post.author.name}
          </AuthorLink>
          <p className="truncate text-xs text-fg-muted">
            {post.author.username && `@${post.author.username} · `}
            {timeAgo(post.created_at)}
          </p>
        </div>
        {post.category && <Badge variant="secondary">{post.category.name}</Badge>}
        {post.is_owner && post.visibility !== "public" && <Badge variant="warning">{VIS_LABEL[post.visibility]}</Badge>}
        <PostMenu post={post} />
      </div>
      <VideoPlayer post={post} />
      <div className="space-y-1 p-4 pb-2">
        <Link href={`/app/comunidade/post/${post.id}`} className="line-clamp-2 font-semibold hover:text-brand-light">
          {post.title}
        </Link>
        {post.description && <p className="line-clamp-2 whitespace-pre-line text-sm text-fg-muted">{post.description}</p>}
      </div>
      <div className="px-2 pb-2">
        <PostActions post={post} onComment={() => router.push(`/app/comunidade/post/${post.id}#comentarios`)} />
      </div>
    </Card>
  );
}
