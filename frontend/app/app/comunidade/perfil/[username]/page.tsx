"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { CalendarDays, Lock, Pencil, UserCheck, UserPlus } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { InfinitePosts } from "@/components/community/infinite-posts";
import { UserAvatar } from "@/components/community/user-avatar";
import { formatCompact, parseUtc } from "@/components/community/time-ago";
import { useFollow, useProfile, useProfilePosts } from "@/hooks/use-community";

export default function ProfilePage() {
  const { username } = useParams<{ username: string }>();
  const profile = useProfile(username);
  const posts = useProfilePosts(username);
  const follow = useFollow(username);
  const p = profile.data;
  const isPrivate = posts.data?.pages[0]?.private;
  return (
    <div>
      {profile.error && <ErrorAlert error={profile.error} />}
      {profile.isLoading && <Skeleton className="h-52" />}
      {p && (
        <Card className="relative mb-8 overflow-hidden p-6">
          <div className="pointer-events-none absolute inset-x-0 top-0 h-24 border-b border-line-soft bg-gradient-to-r from-card-2 to-bg-alt" />
          <div className="relative flex flex-col gap-5 sm:flex-row sm:items-end">
            <UserAvatar name={p.name} url={p.avatar_url} className="size-24 text-2xl ring-4 ring-card" />
            <div className="min-w-0 flex-1">
              <h1 className="truncate page-title">{p.name}</h1>
              <p className="text-sm text-fg-muted">@{p.username}</p>
              {p.bio && <p className="mt-2 max-w-2xl whitespace-pre-line text-sm">{p.bio}</p>}
              <p className="mt-2 flex items-center gap-1.5 text-xs text-fg-muted">
                <CalendarDays className="size-3.5" /> Na CLIPIA desde{" "}
                {parseUtc(p.joined_at).toLocaleDateString("pt-BR", { month: "long", year: "numeric" })}
              </p>
            </div>
            {p.is_me ? (
              <Button asChild variant="secondary">
                <Link href="/app/configuracoes">
                  <Pencil /> Editar perfil
                </Link>
              </Button>
            ) : (
              <Button
                variant={p.is_following ? "secondary" : "default"}
                loading={follow.isPending}
                onClick={() => follow.mutate(!p.is_following, { onError: (e) => toast.error("Não foi possível concluir", e.message) })}
              >
                {p.is_following ? <UserCheck /> : <UserPlus />} {p.is_following ? "Seguindo" : "Seguir"}
              </Button>
            )}
          </div>
          <dl className="relative mt-6 grid grid-cols-2 gap-3 sm:grid-cols-5">
            {[
              ["Publicações", p.posts],
              ["Seguidores", p.followers],
              ["Seguindo", p.following],
              ["Visualizações", p.views_received],
              ["Curtidas", p.likes_received],
            ].map(([l, v]) => (
              <div key={l} className="rounded-xl border border-line bg-card-2 p-3">
                <dt className="text-xs text-fg-muted">{l}</dt>
                <dd className="text-lg font-semibold">{formatCompact(v as number)}</dd>
              </div>
            ))}
          </dl>
        </Card>
      )}
      {isPrivate ? (
        <Card className="flex flex-col items-center gap-2 p-10 text-center">
          <Lock className="size-6 text-fg-muted" />
          <p className="font-medium">Perfil privado</p>
          <p className="text-sm text-fg-muted">As publicações deste criador não estão visíveis.</p>
        </Card>
      ) : (
        p && <InfinitePosts query={posts} empty={{ title: "Nenhuma publicação", description: p.is_me ? "Publique um vídeo a partir de um projeto concluído." : "Este criador ainda não publicou vídeos." }} />
      )}
    </div>
  );
}
