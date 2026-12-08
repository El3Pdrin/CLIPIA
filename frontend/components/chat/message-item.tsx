"use client";
import * as React from "react";
import Link from "next/link";
import { Ban, Check, CornerUpLeft, Flag, MoreHorizontal, Pencil, SmilePlus, Trash2, X } from "lucide-react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Textarea } from "@/components/ui/textarea";
import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/toast";
import { UserAvatar } from "@/components/community/user-avatar";
import { parseUtc } from "@/components/community/time-ago";
import { useMessageAction } from "@/hooks/use-chat";
import type { ChatMessage } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Linkify } from "./linkify";

export function formatTime(iso: string) {
  return parseUtc(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
}

export function MessageItem({
  m,
  meId,
  isAdmin,
  emojis,
  grouped,
  blocked,
  onReply,
  onReport,
  onBlock,
}: {
  m: ChatMessage;
  meId: string;
  isAdmin: boolean;
  emojis: string[];
  grouped: boolean;
  blocked: boolean;
  onReply: (m: ChatMessage) => void;
  onReport: (m: ChatMessage) => void;
  onBlock: (m: ChatMessage) => void;
}) {
  const [editing, setEditing] = React.useState(false);
  const [draft, setDraft] = React.useState(m.body);
  const [reveal, setReveal] = React.useState(false);
  const action = useMessageAction();
  const mine = m.author.id === meId;
  const run = (a: Parameters<typeof action.mutate>[0], ok?: () => void) =>
    action.mutate(a, { onSuccess: ok, onError: (e) => toast.error("Não foi possível concluir", e.message) });

  if (blocked && !reveal) {
    return (
      <div className="px-4 py-1 pl-16 text-xs italic text-fg-muted">
        Mensagem de usuário bloqueado ·{" "}
        <button type="button" className="underline" onClick={() => setReveal(true)}>
          mostrar
        </button>
      </div>
    );
  }

  const profile = m.author.username ? `/app/comunidade/perfil/${m.author.username}` : undefined;
  return (
    <div id={`msg-${m.id}`} className={cn("group relative flex gap-3 px-4 transition-colors hover:bg-card/60", grouped ? "py-0.5" : "pt-3 pb-0.5")}>
      <div className="w-9 shrink-0">
        {!grouped &&
          (profile ? (
            <Link href={profile}>
              <UserAvatar name={m.author.name} url={m.author.avatar_url} />
            </Link>
          ) : (
            <UserAvatar name={m.author.name} url={m.author.avatar_url} />
          ))}
        {grouped && <span className="hidden pt-1 text-[10px] text-fg-muted group-hover:block">{formatTime(m.created_at)}</span>}
      </div>
      <div className="min-w-0 flex-1">
        {!grouped && (
          <p className="flex items-baseline gap-2 text-sm">
            {profile ? (
              <Link href={profile} className="font-medium hover:underline">
                {m.author.name}
              </Link>
            ) : (
              <span className="font-medium">{m.author.name}</span>
            )}
            <time className="text-xs text-fg-muted" dateTime={m.created_at}>
              {formatTime(m.created_at)}
            </time>
          </p>
        )}
        {m.reply_to && (
          <button
            type="button"
            onClick={() => document.getElementById(`msg-${m.reply_to!.id}`)?.scrollIntoView({ behavior: "smooth", block: "center" })}
            className="mb-1 flex max-w-full items-center gap-1.5 truncate rounded-md border-l-2 border-brand/60 bg-card-2 px-2 py-1 text-left text-xs text-fg-muted"
          >
            <CornerUpLeft className="size-3 shrink-0" />
            <span className="font-medium text-fg">{m.reply_to.author}</span>
            <span className="truncate">{m.reply_to.deleted ? "mensagem excluída" : m.reply_to.body}</span>
          </button>
        )}
        {m.deleted ? (
          <p className="text-sm italic text-fg-muted">{m.removed_by_moderation ? "Mensagem removida pela moderação" : "Mensagem excluída"}</p>
        ) : editing ? (
          <div className="space-y-2 py-1">
            <Textarea
              value={draft}
              autoFocus
              rows={2}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  if (draft.trim()) run({ id: m.id, action: "edit", body: draft.trim() }, () => setEditing(false));
                }
                if (e.key === "Escape") setEditing(false);
              }}
              aria-label="Editar mensagem"
            />
            <div className="flex gap-2">
              <Button size="sm" loading={action.isPending} disabled={!draft.trim()} onClick={() => run({ id: m.id, action: "edit", body: draft.trim() }, () => setEditing(false))}>
                <Check /> Salvar
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                <X /> Cancelar
              </Button>
            </div>
          </div>
        ) : (
          <>
            {m.body && (
              <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">
                <Linkify text={m.body} />
                {m.edited_at && <span className="ml-1 text-[10px] text-fg-muted">(editada)</span>}
              </p>
            )}
            {m.attachments.length > 0 && (
              <div className="mt-1.5 flex flex-wrap gap-2">
                {m.attachments.map((a) =>
                  a.kind === "image" ? (
                    <a key={a.id} href={a.url} target="_blank" rel="noopener noreferrer" className="block overflow-hidden rounded-lg border border-line">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img src={a.url} alt="Imagem enviada" loading="lazy" className="max-h-72 max-w-[min(100%,20rem)] object-cover" />
                    </a>
                  ) : (
                    <video key={a.id} src={a.url} controls preload="metadata" className="max-h-72 max-w-[min(100%,24rem)] rounded-lg border border-line bg-black" />
                  ),
                )}
              </div>
            )}
            {m.link_preview && (
              <a
                href={m.link_preview.url}
                target="_blank"
                rel="noopener noreferrer nofollow ugc"
                className="mt-1.5 flex max-w-md overflow-hidden rounded-lg border border-line bg-card-2 hover:border-brand/50"
              >
                {m.link_preview.image && (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={m.link_preview.image} alt="" loading="lazy" className="size-20 shrink-0 object-cover" referrerPolicy="no-referrer" />
                )}
                <span className="min-w-0 p-2">
                  <span className="block text-[11px] text-fg-muted">{m.link_preview.site}</span>
                  <span className="line-clamp-1 text-sm font-medium">{m.link_preview.title}</span>
                  {m.link_preview.description && <span className="line-clamp-2 text-xs text-fg-muted">{m.link_preview.description}</span>}
                </span>
              </a>
            )}
            {m.reactions.length > 0 && (
              <div className="mt-1 flex flex-wrap gap-1">
                {m.reactions.map((r) => {
                  const me = r.user_ids.includes(meId);
                  return (
                    <button
                      key={r.emoji}
                      type="button"
                      onClick={() => run({ id: m.id, action: "react", emoji: r.emoji })}
                      aria-pressed={me}
                      className={cn(
                        "flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs transition-colors",
                        me ? "border-brand bg-brand/20" : "border-line bg-card-2 hover:border-brand/50",
                      )}
                    >
                      <span>{r.emoji}</span> {r.count}
                    </button>
                  );
                })}
              </div>
            )}
          </>
        )}
      </div>
      {!m.deleted && !editing && (
        <div className="absolute -top-3 right-4 hidden items-center rounded-lg border border-line bg-card shadow-lg group-hover:flex group-focus-within:flex">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button type="button" className="p-1.5 text-fg-muted hover:text-fg" aria-label="Reagir">
                <SmilePlus className="size-4" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent className="flex min-w-0 gap-1 p-1">
              {emojis.map((e) => (
                <button key={e} type="button" className="rounded p-1 text-lg hover:bg-card-2" onClick={() => run({ id: m.id, action: "react", emoji: e })} aria-label={`Reagir com ${e}`}>
                  {e}
                </button>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
          <button type="button" className="p-1.5 text-fg-muted hover:text-fg" onClick={() => onReply(m)} aria-label="Responder">
            <CornerUpLeft className="size-4" />
          </button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button type="button" className="p-1.5 text-fg-muted hover:text-fg" aria-label="Mais ações">
                <MoreHorizontal className="size-4" />
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent>
              {mine && m.body && (
                <DropdownMenuItem
                  onSelect={() => {
                    setDraft(m.body);
                    setEditing(true);
                  }}
                >
                  <Pencil /> Editar
                </DropdownMenuItem>
              )}
              {(mine || isAdmin) && (
                <DropdownMenuItem onSelect={() => window.confirm("Excluir esta mensagem?") && run({ id: m.id, action: "delete" })}>
                  <Trash2 /> {mine ? "Excluir" : "Remover (moderação)"}
                </DropdownMenuItem>
              )}
              {!mine && (
                <>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onSelect={() => onReport(m)}>
                    <Flag /> Denunciar
                  </DropdownMenuItem>
                  <DropdownMenuItem onSelect={() => onBlock(m)}>
                    <Ban /> {blocked ? "Desbloquear usuário" : "Bloquear usuário"}
                  </DropdownMenuItem>
                </>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      )}
    </div>
  );
}
