"use client";
import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Clapperboard, MessagesSquare, UserRound } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { InfinitePosts } from "@/components/community/infinite-posts";
import { ChatView } from "@/components/chat/chat-view";
import { useMe } from "@/hooks/use-auth";
import { useRooms } from "@/hooks/use-chat";
import { useFeed } from "@/hooks/use-community";
import type { FeedFilter } from "@/lib/types";
import { cn } from "@/lib/utils";

const FILTERS: [FeedFilter, string][] = [
  ["for_you", "Para você"],
  ["recent", "Mais recentes"],
  ["popular", "Mais populares"],
  ["liked", "Mais curtidos"],
  ["viewed", "Mais visualizados"],
  ["3d", "Vídeos 3D"],
  ["clips", "Cortes e clipes"],
  ["youtube", "Vídeos para YouTube"],
  ["following", "Seguindo"],
];

type Tab = "feed" | "chat";

function Feed() {
  const [filter, setFilter] = React.useState<FeedFilter>("for_you");
  const feed = useFeed(filter);
  return (
    <>
      <div className="sticky top-16 z-20 -mx-4 mb-6 overflow-x-auto [scrollbar-width:none] bg-bg/90 px-4 py-3 backdrop-blur lg:-mx-8 lg:px-8">
        <div className="flex gap-2 lg:flex-wrap" role="tablist" aria-label="Filtros do feed">
          {FILTERS.map(([v, l]) => (
            <button
              key={v}
              role="tab"
              aria-selected={filter === v}
              onClick={() => setFilter(v)}
              className={cn(
                "shrink-0 rounded-full border px-3.5 py-1.5 text-sm transition-colors",
                filter === v ? "border-brand bg-card-2 text-fg" : "border-line text-fg-muted hover:bg-card hover:text-fg",
              )}
            >
              {l}
            </button>
          ))}
        </div>
      </div>
      <InfinitePosts
        query={feed}
        empty={
          filter === "following"
            ? { title: "Nada por aqui ainda", description: "Siga criadores para ver as publicações deles neste filtro." }
            : {
                title: "Nenhuma publicação ainda",
                description: "Crie um vídeo e publique na comunidade para ser o primeiro.",
                action: (
                  <Button asChild>
                    <Link href="/app/projetos">Ir para meus projetos</Link>
                  </Button>
                ),
              }
        }
      />
    </>
  );
}

function CommunityView() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const tab: Tab = params.get("aba") === "chat" ? "chat" : "feed";
  const { data: me } = useMe();
  const rooms = useRooms();
  const unread = rooms.data?.reduce((n, r) => n + (r.unread_count || 0), 0) ?? 0;

  const go = (t: Tab) => {
    if (t === tab) return;
    router.replace(t === "chat" ? `${pathname}?aba=chat` : pathname, { scroll: false });
  };

  const TABS: { id: Tab; label: string; icon: React.ComponentType<{ className?: string }>; badge?: number }[] = [
    { id: "feed", label: "Publicações", icon: Clapperboard },
    { id: "chat", label: "Bate-papo", icon: MessagesSquare, badge: unread },
  ];

  return (
    <div>
      <PageHeader
        title="Comunidade"
        description="Descubra vídeos criados na CLIPIA e converse em tempo real com outros criadores."
        actions={
          me?.profile.username && (
            <Button asChild variant="secondary">
              <Link href={`/app/comunidade/perfil/${me.profile.username}`}>
                <UserRound /> Meu perfil
              </Link>
            </Button>
          )
        }
      />
      <div className="mb-4 flex gap-1 border-b border-line" role="tablist" aria-label="Seções da comunidade">
        {TABS.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => go(t.id)}
            className={cn(
              "-mb-px flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-medium transition-colors",
              tab === t.id ? "border-brand text-fg" : "border-transparent text-fg-muted hover:text-fg",
            )}
          >
            <t.icon className="size-4" />
            {t.label}
            {!!t.badge && (
              <span className="rounded-full bg-brand px-1.5 py-0.5 text-[10px] font-semibold leading-none text-on-brand" aria-label={`${t.badge} não lidas`}>
                {t.badge > 99 ? "99+" : t.badge}
              </span>
            )}
          </button>
        ))}
      </div>
      {tab === "chat" ? (
        <ChatView className="h-[calc(100dvh-15rem)] min-h-[460px] rounded-2xl border border-line bg-bg" />
      ) : (
        <Feed />
      )}
    </div>
  );
}

export default function CommunityPage() {
  return (
    <React.Suspense fallback={<Skeleton className="h-[70vh]" />}>
      <CommunityView />
    </React.Suspense>
  );
}
