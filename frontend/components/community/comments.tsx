"use client";
import * as React from "react";
import { Flag, Heart, MessageSquareReply, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { useMe } from "@/hooks/use-auth";
import { useAddComment, useCommentAction, useComments, useReplies } from "@/hooks/use-community";
import type { Comment, Post } from "@/lib/types";
import { cn } from "@/lib/utils";
import { AuthorLink } from "./post-card";
import { ReportDialog } from "./report-dialog";
import { UserAvatar } from "./user-avatar";
import { formatCompact, timeAgo } from "./time-ago";

function CommentForm({
  postId,
  parentId,
  autoFocus,
  onDone,
  placeholder = "Escreva um comentário…",
}: {
  postId: string;
  parentId?: string;
  autoFocus?: boolean;
  onDone?: () => void;
  placeholder?: string;
}) {
  const [body, setBody] = React.useState("");
  const add = useAddComment(postId);
  const { data: me } = useMe();
  const submit = () => {
    if (!body.trim()) return;
    add.mutate(
      { body: body.trim(), parent_id: parentId ?? null },
      {
        onSuccess: () => {
          setBody("");
          onDone?.();
        },
        onError: (e) => toast.error("Não foi possível comentar", e.message),
      },
    );
  };
  return (
    <div className="flex gap-3">
      {me && <UserAvatar name={me.profile.name} url={me.profile.avatar_url} className="size-8" />}
      <div className="flex-1 space-y-2">
        <Textarea
          value={body}
          autoFocus={autoFocus}
          maxLength={2000}
          rows={parentId ? 2 : 3}
          placeholder={placeholder}
          onChange={(e) => setBody(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit();
          }}
          aria-label={placeholder}
        />
        <div className="flex justify-end gap-2">
          {onDone && parentId && (
            <Button size="sm" variant="ghost" onClick={onDone}>
              Cancelar
            </Button>
          )}
          <Button size="sm" disabled={!body.trim()} loading={add.isPending} onClick={submit}>
            {parentId ? "Responder" : "Comentar"}
          </Button>
        </div>
      </div>
    </div>
  );
}

function CommentItem({ c, post, isReply }: { c: Comment; post: Post; isReply?: boolean }) {
  const [replying, setReplying] = React.useState(false);
  const [showReplies, setShowReplies] = React.useState(false);
  const [confirm, setConfirm] = React.useState(false);
  const [report, setReport] = React.useState(false);
  const action = useCommentAction(post.id);
  const replies = useReplies(c.id, showReplies && !isReply);
  const { data: me } = useMe();
  const canDelete = c.is_owner || me?.role === "admin";
  return (
    <div className="flex gap-3">
      {c.deleted ? (
        <span className="size-8 shrink-0 rounded-full bg-card-2" />
      ) : (
        <AuthorLink author={c.author}>
          <UserAvatar name={c.author.name} url={c.author.avatar_url} className="size-8" />
        </AuthorLink>
      )}
      <div className="min-w-0 flex-1">
        <div className="rounded-xl bg-card-2 px-3 py-2">
          {c.deleted ? (
            <p className="text-sm italic text-fg-muted">Comentário excluído</p>
          ) : (
            <>
              <p className="text-xs">
                <AuthorLink author={c.author} className="font-medium hover:underline">
                  {c.author.name}
                </AuthorLink>
                <span className="ml-2 text-fg-muted">{timeAgo(c.created_at)}</span>
              </p>
              <p className="mt-0.5 whitespace-pre-line break-words text-sm">{c.body}</p>
            </>
          )}
        </div>
        {!c.deleted && (
          <div className="mt-1 flex flex-wrap items-center gap-1 text-xs text-fg-muted">
            <button
              type="button"
              className={cn("flex items-center gap-1 rounded px-1.5 py-1 hover:text-fg", c.liked_by_me && "text-magenta")}
              onClick={() => action.mutate({ c, action: c.liked_by_me ? "unlike" : "like" })}
              aria-pressed={c.liked_by_me}
              aria-label="Curtir comentário"
            >
              <Heart className={cn("size-3.5", c.liked_by_me && "fill-current")} /> {c.like_count > 0 && formatCompact(c.like_count)}
            </button>
            {post.status === "active" && (
              <button type="button" className="flex items-center gap-1 rounded px-1.5 py-1 hover:text-fg" onClick={() => setReplying((v) => !v)}>
                <MessageSquareReply className="size-3.5" /> Responder
              </button>
            )}
            {canDelete && (
              <button type="button" className="flex items-center gap-1 rounded px-1.5 py-1 hover:text-red-300" onClick={() => setConfirm(true)}>
                <Trash2 className="size-3.5" /> Excluir
              </button>
            )}
            {!c.is_owner && (
              <button type="button" className="flex items-center gap-1 rounded px-1.5 py-1 hover:text-fg" onClick={() => setReport(true)}>
                <Flag className="size-3.5" /> Denunciar
              </button>
            )}
          </div>
        )}
        {replying && (
          <div className="mt-2">
            <CommentForm postId={post.id} parentId={c.parent_id ?? c.id} autoFocus onDone={() => { setReplying(false); setShowReplies(true); }} placeholder="Escreva uma resposta…" />
          </div>
        )}
        {!isReply && c.reply_count > 0 && (
          <button type="button" className="mt-1 px-1.5 text-xs font-medium text-brand-light hover:underline" onClick={() => setShowReplies((v) => !v)}>
            {showReplies ? "Ocultar respostas" : `Ver ${c.reply_count} ${c.reply_count === 1 ? "resposta" : "respostas"}`}
          </button>
        )}
        {showReplies && !isReply && (
          <div className="mt-3 space-y-3">
            {replies.isLoading && <Skeleton className="h-12" />}
            {replies.data?.items.map((r) => <CommentItem key={r.id} c={r} post={post} isReply />)}
          </div>
        )}
      </div>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title="Excluir comentário?"
        description="Esta ação não pode ser desfeita."
        confirmLabel="Excluir"
        destructive
        loading={action.isPending}
        onConfirm={() =>
          action.mutate(
            { c, action: "delete" },
            { onSuccess: () => setConfirm(false), onError: (e) => toast.error("Não foi possível excluir", e.message) },
          )
        }
      />
      <ReportDialog target={report ? { type: "comment", id: c.id } : null} onOpenChange={setReport} />
    </div>
  );
}

export function CommentsSection({ post }: { post: Post }) {
  const [limit, setLimit] = React.useState(20);
  const list = useComments(post.id, limit);
  const items = list.data?.items ?? [];
  return (
    <section id="comentarios" className="scroll-mt-24 space-y-5">
      <h2 className="text-[19px] font-semibold tracking-tight">Comentários ({formatCompact(post.comment_count)})</h2>
      {post.status === "active" && <CommentForm postId={post.id} />}
      {list.error && <ErrorAlert error={list.error} />}
      {list.isLoading ? (
        <div className="space-y-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-16" />
          ))}
        </div>
      ) : items.length ? (
        <div className="space-y-4">
          {items.map((c) => (
            <CommentItem key={c.id} c={c} post={post} />
          ))}
          {items.length < (list.data?.total ?? 0) && (
            <Button variant="ghost" size="sm" loading={list.isFetching} onClick={() => setLimit((l) => l + 20)}>
              Carregar mais comentários
            </Button>
          )}
        </div>
      ) : (
        <p className="py-6 text-center text-sm text-fg-muted">Seja o primeiro a comentar.</p>
      )}
    </section>
  );
}
