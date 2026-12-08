"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, FolderOpen } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorAlert } from "@/components/api-error";
import { AuthorLink, PostActions, PostMenu } from "@/components/community/post-card";
import { CommentsSection } from "@/components/community/comments";
import { UserAvatar } from "@/components/community/user-avatar";
import { VideoPlayer } from "@/components/community/video-player";
import { timeAgo } from "@/components/community/time-ago";
import { usePost } from "@/hooks/use-community";
import { formatDateTime } from "@/lib/format";

export default function PostPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { data: post, isLoading, error } = usePost(id);
  return (
    <div className="mx-auto max-w-3xl">
      <Button variant="ghost" size="sm" className="mb-4" onClick={() => router.back()}>
        <ArrowLeft /> Voltar
      </Button>
      {error && <ErrorAlert error={error} />}
      {isLoading && <Skeleton className="h-[600px]" />}
      {post && (
        <div className="space-y-8">
          <Card className="overflow-hidden">
            {post.status === "removed" && (
              <p className="border-b border-line bg-red-500/10 px-4 py-2 text-sm text-red-300">Esta publicação foi removida pela moderação.</p>
            )}
            <VideoPlayer post={post} autoFocus />
            <div className="space-y-4 p-5">
              <div className="flex items-start gap-3">
                <h1 className="flex-1 text-xl font-semibold">{post.title}</h1>
                <PostMenu post={post} afterDelete={() => router.push("/app/comunidade")} />
              </div>
              <div className="flex items-center gap-3">
                <AuthorLink author={post.author}>
                  <UserAvatar name={post.author.name} url={post.author.avatar_url} />
                </AuthorLink>
                <div className="min-w-0 flex-1">
                  <AuthorLink author={post.author} className="block truncate text-sm font-medium hover:underline">
                    {post.author.name}
                  </AuthorLink>
                  <p className="text-xs text-fg-muted" title={formatDateTime(post.created_at)}>
                    {post.author.username && `@${post.author.username} · `}
                    {timeAgo(post.created_at)}
                  </p>
                </div>
                {post.category && <Badge variant="secondary">{post.category.name}</Badge>}
              </div>
              {post.description && <p className="whitespace-pre-line text-sm text-fg-muted">{post.description}</p>}
              {post.is_owner && post.project_id && (
                <Link href={`/app/projetos/${post.project_id}`} className="inline-flex items-center gap-1.5 text-sm text-brand-light hover:underline">
                  <FolderOpen className="size-4" /> Abrir projeto original
                </Link>
              )}
              <div className="-mx-2 border-t border-line pt-2">
                <PostActions post={post} onComment={() => document.getElementById("comentarios")?.scrollIntoView({ behavior: "smooth" })} />
              </div>
            </div>
          </Card>
          <CommentsSection post={post} />
        </div>
      )}
    </div>
  );
}
