"use client";
import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Archive, ArrowLeft, Loader2, Lock, MessagesSquare, Pencil, Plus, Users, WifiOff } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { UserAvatar } from "@/components/community/user-avatar";
import { parseUtc } from "@/components/community/time-ago";
import { Composer } from "@/components/chat/composer";
import { ReportMessageDialog, RoomAdminDialog } from "@/components/chat/dialogs";
import { MessageItem } from "@/components/chat/message-item";
import { RoomIcon } from "@/components/chat/room-icon";
import { useMe } from "@/hooks/use-auth";
import { useBlocks, useChatConfig, useMarkRead, useMessages, useOnline, useRooms, useToggleBlock } from "@/hooks/use-chat";
import { useChatSocket, type SocketState } from "@/hooks/use-chat-socket";
import type { ChatMessage, ChatRoom } from "@/lib/types";
import { cn } from "@/lib/utils";

const STATE_LABEL: Record<SocketState, string> = {
  connecting: "Conectando…",
  open: "Conectado",
  reconnecting: "Reconectando…",
  offline: "Sem conexão",
};

function dayLabel(iso: string) {
  const d = parseUtc(iso);
  const today = new Date();
  const y = new Date(today);
  y.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return "Hoje";
  if (d.toDateString() === y.toDateString()) return "Ontem";
  return d.toLocaleDateString("pt-BR", { day: "2-digit", month: "long", year: "numeric" });
}

function RoomList({ rooms, active, onSelect, isAdmin, onNew }: { rooms: ChatRoom[]; active?: string; onSelect: (r: ChatRoom) => void; isAdmin: boolean; onNew: () => void }) {
  return (
    <nav className="flex h-full flex-col" aria-label="Salas">
      <div className="flex items-center justify-between px-4 py-3">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-fg-muted">Salas</h2>
        {isAdmin && (
          <Button variant="ghost" size="icon" className="size-7" onClick={onNew} aria-label="Nova sala">
            <Plus />
          </Button>
        )}
      </div>
      <ul className="flex-1 space-y-0.5 overflow-y-auto px-2 pb-3">
        {rooms.map((r) => (
          <li key={r.id}>
            <button
              type="button"
              onClick={() => onSelect(r)}
              aria-current={active === r.id ? "true" : undefined}
              className={cn(
                "flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left transition-colors",
                active === r.id ? "bg-gradient-to-r from-brand/25 to-brand/5" : "hover:bg-card",
                r.is_archived && "opacity-60",
              )}
            >
              <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-card-2">
                <RoomIcon name={r.icon} className="size-4 text-brand-light" />
              </span>
              <span className="min-w-0 flex-1">
                <span className={cn("block truncate text-sm", r.unread_count > 0 ? "font-semibold text-fg" : "text-fg")}>{r.name}</span>
                <span className="flex items-center gap-1 text-[11px] text-fg-muted">
                  {r.online_count > 0 && <span className="size-1.5 rounded-full bg-emerald-400" />}
                  {r.online_count} online · {r.member_count} membros
                </span>
              </span>
              {r.is_archived ? (
                <Archive className="size-3.5 text-fg-muted" />
              ) : r.access === "readonly" ? (
                <Lock className="size-3.5 text-fg-muted" />
              ) : null}
              {r.unread_count > 0 && (
                <span className="rounded-full bg-brand px-1.5 py-0.5 text-[10px] font-semibold text-white" aria-label={`${r.unread_count} não lidas`}>
                  {r.unread_count > 98 ? "99+" : r.unread_count}
                </span>
              )}
            </button>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function ChatView({ className }: { className?: string }) {
  const params = useSearchParams();
  const router = useRouter();
  const { data: me } = useMe();
  const rooms = useRooms();
  const cfg = useChatConfig();
  const blocks = useBlocks();
  const toggleBlock = useToggleBlock();
  const markRead = useMarkRead();
  const slug = params.get("sala");
  const active = rooms.data?.find((r) => r.slug === slug) ?? (slug ? undefined : rooms.data?.[0]);
  const roomId = active?.id;
  const messages = useMessages(roomId);
  const [replyTo, setReplyTo] = React.useState<ChatMessage | null>(null);
  const [report, setReport] = React.useState<ChatMessage | null>(null);
  const [adminRoom, setAdminRoom] = React.useState<ChatRoom | null | "new">(null);
  const [typing, setTyping] = React.useState<Record<string, { name: string; until: number }>>({});
  const [presenceVersion, setPresenceVersion] = React.useState(0);
  const [showMobileRoom, setShowMobileRoom] = React.useState(!!slug);
  const listRef = React.useRef<HTMLDivElement>(null);
  const atBottom = React.useRef(true);
  const readTimer = React.useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const online = useOnline(roomId, presenceVersion);
  const blocked = React.useMemo(() => new Set(blocks.data?.items.map((b) => b.id)), [blocks.data]);

  const scheduleRead = React.useCallback(() => {
    if (!roomId || document.visibilityState !== "visible") return;
    clearTimeout(readTimer.current);
    readTimer.current = setTimeout(() => markRead.mutate(roomId), 600);
  }, [roomId, markRead]);

  const socket = useChatSocket(roomId, {
    onPresence: (rid) => rid === roomId && setPresenceVersion((v) => v + 1),
    onTyping: (rid, u) => {
      if (rid !== roomId || u.id === me?.id) return;
      setTyping((t) => ({ ...t, [u.id]: { name: u.name, until: Date.now() + 4000 } }));
    },
    onIncoming: (rid, authorId) => {
      if (rid === roomId && authorId !== me?.id) scheduleRead();
      if (rid === roomId && atBottom.current) requestAnimationFrame(() => listRef.current?.scrollTo({ top: listRef.current.scrollHeight }));
    },
  });

  React.useEffect(() => {
    if (!Object.keys(typing).length) return;
    const t = setTimeout(() => setTyping((cur) => Object.fromEntries(Object.entries(cur).filter(([, v]) => v.until > Date.now()))), 1000);
    return () => clearTimeout(t);
  }, [typing]);

  // Ao trocar de sala: limpa estado efêmero (ajuste durante o render, sem efeito em cascata)
  const [seenRoom, setSeenRoom] = React.useState(roomId);
  if (seenRoom !== roomId) {
    setSeenRoom(roomId);
    setReplyTo(null);
    setTyping({});
  }
  React.useEffect(() => {
    atBottom.current = true;
    if (roomId) scheduleRead();
  }, [roomId]); // eslint-disable-line react-hooks/exhaustive-deps

  React.useEffect(() => {
    const onVis = () => document.visibilityState === "visible" && scheduleRead();
    document.addEventListener("visibilitychange", onVis);
    return () => document.removeEventListener("visibilitychange", onVis);
  }, [scheduleRead]);

  const items = React.useMemo(() => (messages.data ? [...messages.data.pages].reverse().flatMap((p) => p.items) : []), [messages.data]);
  const firstLoad = messages.isSuccess && messages.data.pages.length === 1;
  React.useLayoutEffect(() => {
    if (firstLoad && listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [firstLoad, roomId]);

  const loadOlder = async () => {
    const el = listRef.current;
    const prev = el?.scrollHeight ?? 0;
    await messages.fetchNextPage();
    requestAnimationFrame(() => el && (el.scrollTop = el.scrollHeight - prev));
  };

  const select = (r: ChatRoom) => {
    router.replace(`/app/comunidade?aba=chat&sala=${r.slug}`, { scroll: false });
    setShowMobileRoom(true);
  };

  const onBlock = (m: ChatMessage) => {
    const on = !blocked.has(m.author.id);
    if (on && !window.confirm(`Bloquear ${m.author.name}? Você deixará de ver as mensagens dessa pessoa.`)) return;
    toggleBlock.mutate(
      { userId: m.author.id, on },
      { onSuccess: () => toast.success(on ? "Usuário bloqueado" : "Usuário desbloqueado"), onError: (e) => toast.error("Não foi possível concluir", e.message) },
    );
  };

  if (rooms.error) return <ErrorAlert error={rooms.error} />;
  const isAdmin = me?.role === "admin";
  const typingNames = Object.values(typing).map((t) => t.name);

  return (
    <div className={cn("flex overflow-hidden", className)}>
      <aside className={cn("w-full shrink-0 border-r border-line bg-bg2 md:block md:w-72", showMobileRoom ? "hidden" : "block")}>
        {rooms.isLoading ? (
          <div className="space-y-2 p-4">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-12" />
            ))}
          </div>
        ) : (
          <RoomList rooms={rooms.data ?? []} active={roomId} onSelect={select} isAdmin={isAdmin} onNew={() => setAdminRoom("new")} />
        )}
      </aside>
      <section className={cn("min-w-0 flex-1 flex-col md:flex", showMobileRoom ? "flex" : "hidden")}>
        {active ? (
          <>
            <header className="flex items-center gap-3 border-b border-line px-4 py-3">
              <Button variant="ghost" size="icon" className="md:hidden" onClick={() => setShowMobileRoom(false)} aria-label="Voltar às salas">
                <ArrowLeft />
              </Button>
              <span className="flex size-9 items-center justify-center rounded-lg bg-card-2">
                <RoomIcon name={active.icon} className="size-4 text-brand-light" />
              </span>
              <div className="min-w-0 flex-1">
                <h1 className="truncate font-semibold">{active.name}</h1>
                <p className="truncate text-xs text-fg-muted">{active.description}</p>
              </div>
              <span
                className={cn(
                  "hidden items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs sm:flex",
                  socket.state === "open" ? "border-emerald-500/30 text-emerald-300" : "border-amber-500/30 text-amber-300",
                )}
                role="status"
              >
                {socket.state === "open" ? <span className="size-1.5 rounded-full bg-emerald-400" /> : socket.state === "offline" ? <WifiOff className="size-3" /> : <Loader2 className="size-3 animate-spin" />}
                {STATE_LABEL[socket.state]}
              </span>
              <span className="flex items-center gap-1 text-xs text-fg-muted" title="Usuários com conexão ativa nesta sala">
                <Users className="size-4" /> {active.online_count}
              </span>
              {isAdmin && (
                <Button variant="ghost" size="icon" className="size-8" onClick={() => setAdminRoom(active)} aria-label="Gerenciar sala">
                  <Pencil />
                </Button>
              )}
            </header>
            {socket.state !== "open" && socket.state !== "connecting" && (
              <div className="border-b border-amber-500/20 bg-amber-500/10 px-4 py-1.5 text-xs text-amber-200">
                {socket.state === "offline" ? "Você está sem conexão. As mensagens serão atualizadas ao reconectar." : "Conexão em tempo real interrompida. Tentando reconectar…"}
              </div>
            )}
            <div className="flex min-h-0 flex-1">
              <div
                ref={listRef}
                className="min-w-0 flex-1 overflow-y-auto py-2"
                onScroll={(e) => {
                  const el = e.currentTarget;
                  atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
                }}
                aria-live="polite"
              >
                {messages.isLoading && (
                  <div className="space-y-3 p-4">
                    {Array.from({ length: 6 }).map((_, i) => (
                      <Skeleton key={i} className="h-12" />
                    ))}
                  </div>
                )}
                {messages.error && <ErrorAlert error={messages.error} className="m-4" />}
                {messages.hasNextPage && (
                  <div className="flex justify-center py-2">
                    <Button variant="ghost" size="sm" loading={messages.isFetchingNextPage} onClick={loadOlder}>
                      Carregar mensagens anteriores
                    </Button>
                  </div>
                )}
                {messages.isSuccess && !items.length && (
                  <div className="flex h-full flex-col items-center justify-center gap-2 p-8 text-center">
                    <MessagesSquare className="size-10 text-brand-light/60" />
                    <p className="font-medium">Nenhuma mensagem ainda</p>
                    <p className="text-sm text-fg-muted">Comece a conversa em #{active.name}.</p>
                  </div>
                )}
                {items.map((m, i) => {
                  const prev = items[i - 1];
                  const newDay = !prev || parseUtc(prev.created_at).toDateString() !== parseUtc(m.created_at).toDateString();
                  const grouped =
                    !!prev && !newDay && prev.author.id === m.author.id && !m.reply_to && !prev.deleted &&
                    parseUtc(m.created_at).getTime() - parseUtc(prev.created_at).getTime() < 5 * 60_000;
                  return (
                    <React.Fragment key={m.id}>
                      {newDay && (
                        <div className="my-3 flex items-center gap-3 px-4 text-[11px] text-fg-muted">
                          <span className="h-px flex-1 bg-line" /> {dayLabel(m.created_at)} <span className="h-px flex-1 bg-line" />
                        </div>
                      )}
                      <MessageItem
                        m={m}
                        meId={me?.id ?? ""}
                        isAdmin={isAdmin}
                        emojis={cfg.data?.emojis ?? []}
                        grouped={grouped}
                        blocked={blocked.has(m.author.id)}
                        onReply={setReplyTo}
                        onReport={setReport}
                        onBlock={onBlock}
                      />
                    </React.Fragment>
                  );
                })}
              </div>
              <aside className="hidden w-60 shrink-0 overflow-y-auto border-l border-line p-4 xl:block" aria-label="Usuários online">
                <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-fg-muted">Online — {online.data?.items.length ?? 0}</h2>
                {online.data?.items.length ? (
                  <ul className="space-y-2">
                    {online.data.items.map((u) => (
                      <li key={u.id} className="flex items-center gap-2 text-sm">
                        <span className="relative">
                          <UserAvatar name={u.name} url={u.avatar_url} className="size-7" />
                          <span className="absolute -bottom-0.5 -right-0.5 size-2.5 rounded-full border-2 border-bg bg-emerald-400" />
                        </span>
                        <span className="truncate">{u.name}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-xs text-fg-muted">{socket.state === "open" ? "Ninguém conectado agora." : "Presença indisponível sem conexão."}</p>
                )}
              </aside>
            </div>
            <div className="h-5 px-4 text-xs text-fg-muted" aria-live="polite">
              {typingNames.length > 0 && `${typingNames.slice(0, 2).join(", ")}${typingNames.length > 2 ? " e outros" : ""} ${typingNames.length > 1 ? "estão" : "está"} digitando…`}
            </div>
            <Composer
              key={active.id}
              roomId={active.id}
              roomName={active.name}
              cfg={cfg.data}
              replyTo={replyTo}
              onCancelReply={() => setReplyTo(null)}
              onTyping={socket.typing}
              disabledReason={active.is_archived ? "Esta sala foi arquivada. O histórico continua disponível." : !active.can_post ? "Somente administradores podem enviar mensagens nesta sala." : undefined}
            />
          </>
        ) : (
          !rooms.isLoading && (
            <div className="flex flex-1 items-center justify-center p-8 text-center text-sm text-fg-muted">
              {slug ? "Sala não encontrada." : "Escolha uma sala para começar."}
            </div>
          )
        )}
      </section>
      <ReportMessageDialog message={report} onClose={() => setReport(null)} />
      {adminRoom && (
        <RoomAdminDialog
          key={adminRoom === "new" ? "new" : adminRoom.id}
          room={adminRoom === "new" ? null : adminRoom}
          open
          icons={cfg.data?.icons ?? ["message-circle"]}
          onOpenChange={(v) => !v && setAdminRoom(null)}
        />
      )}
    </div>
  );
}
