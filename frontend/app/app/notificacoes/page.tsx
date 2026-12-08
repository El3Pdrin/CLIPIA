"use client";
import * as React from "react";
import { useRouter } from "next/navigation";
import { Bell, CheckCheck, CreditCard, FolderKanban, Lock, Megaphone, MessagesSquare, Users } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { timeAgo } from "@/components/community/time-ago";
import { useMarkNotification, useNotificationList, useNotificationPrefs, useUpdateNotificationPrefs } from "@/hooks/use-misc";
import { cn } from "@/lib/utils";
import type { NotificationCategory } from "@/lib/types";

const CATEGORY: Record<NotificationCategory, { label: string; icon: React.ComponentType<{ className?: string }> }> = {
  social: { label: "Comunidade", icon: Users },
  chat: { label: "Bate-papo", icon: MessagesSquare },
  projects: { label: "Projetos", icon: FolderKanban },
  billing: { label: "Créditos", icon: CreditCard },
  admin: { label: "Avisos", icon: Megaphone },
};

export default function NotificationsPage() {
  const router = useRouter();
  const [unread, setUnread] = React.useState(false);
  const [category, setCategory] = React.useState<NotificationCategory | "">("");
  const list = useNotificationList({ unread, category });
  const mark = useMarkNotification();
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const unreadCount = list.data?.pages[0]?.unread ?? 0;

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
      <div className="min-w-0">
        <PageHeader
          title="Notificações"
          description="Tudo o que aconteceu na sua conta, em tempo real."
          actions={
            <Button variant="outline" size="sm" disabled={!unreadCount} loading={mark.isPending && mark.variables === "all"} onClick={() => mark.mutate("all")}>
              <CheckCheck /> Marcar todas como lidas
            </Button>
          }
        />
        <div className="mb-4 flex flex-wrap gap-2" role="tablist" aria-label="Filtros">
          <Chip active={!unread && !category} onClick={() => { setUnread(false); setCategory(""); }}>Todas</Chip>
          <Chip active={unread} onClick={() => setUnread((v) => !v)}>Não lidas{unreadCount ? ` (${unreadCount})` : ""}</Chip>
          {(Object.keys(CATEGORY) as NotificationCategory[]).map((c) => (
            <Chip key={c} active={category === c} onClick={() => setCategory(category === c ? "" : c)}>
              {CATEGORY[c].label}
            </Chip>
          ))}
        </div>
        <ErrorAlert error={list.error} className="mb-4" />
        <Card>
          <CardContent className="divide-y divide-line p-0">
            {list.isLoading &&
              Array.from({ length: 5 }).map((_, i) => (
                <div key={i} className="flex gap-3 p-4">
                  <Skeleton className="size-9 rounded-full" />
                  <div className="flex-1 space-y-2">
                    <Skeleton className="h-4 w-1/2" />
                    <Skeleton className="h-3 w-3/4" />
                  </div>
                </div>
              ))}
            {!list.isLoading && !items.length && !list.error && (
              <div className="flex flex-col items-center gap-2 px-4 py-14 text-center text-sm text-fg-muted">
                <Bell className="size-8 opacity-50" />
                {unread || category ? "Nenhuma notificação com esses filtros." : "Você ainda não tem notificações."}
              </div>
            )}
            {items.map((n) => {
              const meta = CATEGORY[n.category] ?? CATEGORY.admin;
              const Icon = meta.icon;
              return (
                <button
                  key={n.id}
                  type="button"
                  className={cn("flex w-full gap-3 p-4 text-left transition-colors hover:bg-card-2", !n.read_at && "bg-brand/5")}
                  onClick={() => {
                    if (!n.read_at) mark.mutate(n.id);
                    if (n.link) router.push(n.link);
                  }}
                >
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-brand/15 text-brand-light">
                    <Icon className="size-4" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-2">
                      <span className="truncate font-medium">{n.title}</span>
                      {!n.read_at && <span className="size-2 shrink-0 rounded-full bg-brand-2" aria-label="Não lida" />}
                    </span>
                    {n.body && <span className="mt-0.5 block text-sm text-fg-muted">{n.body}</span>}
                    <span className="mt-1 block text-xs text-fg-muted/70">
                      {meta.label} · {timeAgo(n.created_at)}
                    </span>
                  </span>
                </button>
              );
            })}
          </CardContent>
        </Card>
        {list.hasNextPage && (
          <div className="mt-4 flex justify-center">
            <Button variant="secondary" loading={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
              Carregar mais
            </Button>
          </div>
        )}
      </div>
      <Preferences />
    </div>
  );
}

function Chip({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      role="tab"
      aria-selected={active}
      onClick={onClick}
      className={cn(
        "rounded-full border px-3 py-1 text-sm transition-colors",
        active ? "border-brand bg-brand/20 text-fg" : "border-line bg-card text-fg-muted hover:text-fg",
      )}
    >
      {children}
    </button>
  );
}

function Preferences() {
  const prefs = useNotificationPrefs();
  const update = useUpdateNotificationPrefs();
  return (
    <Card className="h-fit lg:sticky lg:top-24">
      <CardHeader>
        <CardTitle>Preferências</CardTitle>
        <CardDescription>Escolha o que você quer receber. Avisos financeiros e da plataforma são sempre enviados.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <ErrorAlert error={prefs.error} />
        {prefs.isLoading && Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}
        {prefs.data?.categories.map((c) => (
          <div key={c.key} className="flex items-start justify-between gap-3">
            <div>
              <p className="flex items-center gap-1.5 text-sm font-medium">
                {c.label} {c.locked && <Lock className="size-3 text-fg-muted" aria-label="Obrigatória" />}
              </p>
              <p className="text-xs text-fg-muted">{c.description}</p>
            </div>
            <Switch
              checked={c.enabled}
              disabled={c.locked || update.isPending}
              label={c.label}
              onCheckedChange={(v) =>
                update.mutate({ [c.key]: v }, { onError: () => toast.error("Não foi possível salvar", "Tente novamente.") })
              }
            />
          </div>
        ))}
      </CardContent>
    </Card>
  );
}
