"use client";
import * as React from "react";
import type { UseInfiniteQueryResult, InfiniteData } from "@tanstack/react-query";
import { Users } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/empty-state";
import { ErrorAlert } from "@/components/api-error";
import type { FeedPage } from "@/lib/types";
import { PostCard } from "./post-card";

/** Lista com carregamento incremental (IntersectionObserver + botão de fallback). */
export function InfinitePosts({
  query,
  empty,
}: {
  query: UseInfiniteQueryResult<InfiniteData<FeedPage>>;
  empty: { title: string; description: string; action?: React.ReactNode };
}) {
  const sentinel = React.useRef<HTMLDivElement>(null);
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = query;
  React.useEffect(() => {
    const el = sentinel.current;
    if (!el || !hasNextPage) return;
    const io = new IntersectionObserver((entries) => {
      if (entries[0]?.isIntersecting && !isFetchingNextPage) void fetchNextPage();
    }, { rootMargin: "600px" });
    io.observe(el);
    return () => io.disconnect();
  }, [hasNextPage, isFetchingNextPage, fetchNextPage]);

  const posts = query.data?.pages.flatMap((p) => p.items) ?? [];
  if (query.error) return <ErrorAlert error={query.error} />;
  if (query.isLoading)
    return (
      <div className="grid items-start gap-5 md:grid-cols-2 xl:grid-cols-3">
        {Array.from({ length: 3 }).map((_, i) => (
          <Skeleton key={i} className="h-[380px]" />
        ))}
      </div>
    );
  if (!posts.length) return <EmptyState icon={Users} title={empty.title} description={empty.description} action={empty.action} />;
  return (
    <div className="space-y-6">
      <div className="grid items-start gap-5 md:grid-cols-2 xl:grid-cols-3">
      {posts.map((p, i) => (
        <div key={p.id} className="animate-fade-up min-w-0" style={{ "--i": i % 10 } as React.CSSProperties}>
          <PostCard post={p} />
        </div>
      ))}
      </div>
      <div ref={sentinel} />
      {hasNextPage && (
        <div className="flex justify-center">
          <Button variant="secondary" loading={isFetchingNextPage} onClick={() => fetchNextPage()}>
            Carregar mais
          </Button>
        </div>
      )}
    </div>
  );
}
