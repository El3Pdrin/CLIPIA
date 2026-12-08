"use client";
import * as React from "react";
import Link from "next/link";
import { CalendarDays, ChevronLeft, ChevronRight, ExternalLink, PlaySquare } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorAlert } from "@/components/api-error";
import { usePublications } from "@/hooks/use-youtube";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Publication } from "@/lib/types";

const WEEK = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];
type Group = "agendado" | "publicado" | "pendente" | "falha";
// Agrupamento dos status reais da publicação no YouTube.
const GROUP_OF: Record<string, Group> = {
  scheduled: "agendado", published: "publicado", failed: "falha",
  draft: "pendente", in_review: "pendente", awaiting_approval: "pendente", approved: "pendente", preparing: "pendente", uploading: "pendente",
};
const GROUPS: Record<Group, { label: string; cls: string; dot: string }> = {
  agendado: { label: "Agendado", cls: "bg-brand/20 text-brand-light ring-brand/30", dot: "bg-brand-light" },
  publicado: { label: "Publicado", cls: "bg-emerald-500/15 text-emerald-300 ring-emerald-500/30", dot: "bg-emerald-400" },
  pendente: { label: "Pendente", cls: "bg-amber-500/15 text-amber-300 ring-amber-500/30", dot: "bg-amber-400" },
  falha: { label: "Falha", cls: "bg-red-500/15 text-red-300 ring-red-500/30", dot: "bg-red-400" },
};
const STATUS_DETAIL: Record<string, string> = {
  draft: "Rascunho", in_review: "Em revisão", awaiting_approval: "Aguardando sua confirmação", approved: "Confirmado",
  preparing: "Preparando envio", uploading: "Enviando", scheduled: "Agendado", published: "Publicado", failed: "Falhou",
};
const tag = (p: Publication) => GROUPS[GROUP_OF[p.status]];

const dayKey = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
const when = (p: Publication) => p.published_at ?? p.scheduled_at;

export default function CalendarioPage() {
  const queue = usePublications("queue");
  const history = usePublications("history");
  const [cursor, setCursor] = React.useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [selected, setSelected] = React.useState<string | null>(null);
  const [filter, setFilter] = React.useState<Group | "todos">("todos");

  const items = React.useMemo(() => {
    const all = new Map<string, Publication>();
    for (const p of [...(queue.data?.items ?? []), ...(history.data?.items ?? [])]) if (when(p) && p.status in GROUP_OF) all.set(p.id, p);
    return [...all.values()].sort((a, b) => +new Date(when(a)!) - +new Date(when(b)!));
  }, [queue.data, history.data]);
  const counts = React.useMemo(() => {
    const c: Record<Group, number> = { agendado: 0, publicado: 0, pendente: 0, falha: 0 };
    for (const p of items) c[GROUP_OF[p.status]] += 1;
    return c;
  }, [items]);
  const visible = React.useMemo(() => (filter === "todos" ? items : items.filter((p) => GROUP_OF[p.status] === filter)), [items, filter]);
  const byDay = React.useMemo(() => {
    const m = new Map<string, Publication[]>();
    for (const p of visible) { const k = dayKey(new Date(when(p)!)); m.set(k, [...(m.get(k) ?? []), p]); }
    return m;
  }, [visible]);

  const first = cursor.getDay();
  const days = new Date(cursor.getFullYear(), cursor.getMonth() + 1, 0).getDate();
  const cells = Array.from({ length: Math.ceil((first + days) / 7) * 7 }, (_, i) => {
    const n = i - first + 1;
    return n >= 1 && n <= days ? new Date(cursor.getFullYear(), cursor.getMonth(), n) : null;
  });
  const today = dayKey(new Date());
  const upcoming = visible.filter((p) => p.status !== "published" && new Date(when(p)!) >= new Date()).slice(0, 8);
  const list = selected ? byDay.get(selected) ?? [] : upcoming;
  const loading = queue.isLoading || history.isLoading;
  const move = (k: number) => { setSelected(null); setCursor((c) => new Date(c.getFullYear(), c.getMonth() + k, 1)); };

  return (
    <div className="mx-auto max-w-6xl">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Calendário de Publicações</h1>
          <p className="mt-1 text-sm text-fg-muted">Suas publicações do Estúdio YouTube: agendadas, pendentes, publicadas e com falha.</p>
        </div>
        <Button asChild variant="outline"><Link href="/app/youtube/publicacoes"><PlaySquare className="size-4" /> Gerenciar publicações</Link></Button>
      </div>
      {(queue.error || history.error) && <ErrorAlert error={queue.error ?? history.error} className="mt-6" />}
      <div className="mt-6 flex flex-wrap gap-2" role="group" aria-label="Filtrar por status">
        {(["todos", "agendado", "pendente", "publicado", "falha"] as const).map((g) => (
          <button key={g} type="button" onClick={() => { setFilter(g); setSelected(null); }} aria-pressed={filter === g}
            className={cn("flex items-center gap-2 rounded-full px-3 py-1.5 text-xs font-medium ring-1 transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand",
              filter === g ? "bg-brand/20 text-fg ring-brand/50" : "bg-card text-fg-muted ring-line hover:text-fg")}>
            {g !== "todos" && <span className={cn("size-2 rounded-full", GROUPS[g].dot)} />}
            {g === "todos" ? "Todos" : GROUPS[g].label}
            <span className="tabular-nums text-fg-muted">{g === "todos" ? items.length : counts[g]}</span>
          </button>
        ))}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-6 lg:grid-cols-3">
        <section className="animate-fade-up min-w-0 rounded-2xl border border-line bg-card p-4 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <Button variant="ghost" size="icon" onClick={() => move(-1)} aria-label="Mês anterior"><ChevronLeft className="size-4" /></Button>
            <p className="font-semibold first-letter:uppercase">{cursor.toLocaleDateString("pt-BR", { month: "long", year: "numeric" })}</p>
            <Button variant="ghost" size="icon" onClick={() => move(1)} aria-label="Próximo mês"><ChevronRight className="size-4" /></Button>
          </div>
          <div className="grid grid-cols-7 gap-1 text-center text-[11px] font-medium uppercase tracking-wide text-fg-muted">
            {WEEK.map((w) => <span key={w} className="py-1">{w}</span>)}
          </div>
          {loading ? <Skeleton className="mt-1 h-72" /> : (
            <div className="mt-1 grid grid-cols-7 gap-1">
              {cells.map((d, i) => {
                if (!d) return <span key={i} />;
                const k = dayKey(d);
                const evs = byDay.get(k) ?? [];
                return (
                  <button key={i} type="button" onClick={() => setSelected(selected === k ? null : k)} aria-pressed={selected === k}
                    aria-label={`${d.toLocaleDateString("pt-BR")}: ${evs.length} publicação(ões)`}
                    className={cn("flex min-h-14 flex-col items-center gap-1 rounded-xl border p-1.5 text-sm transition-all duration-200 sm:min-h-20 sm:items-start",
                      selected === k ? "border-brand bg-brand/15" : "border-transparent hover:border-line hover:bg-card-2",
                      k === today && "ring-1 ring-brand-light/60")}>
                    <span className={cn("text-xs tabular-nums", k === today ? "font-semibold text-brand-light" : "text-fg-muted")}>{d.getDate()}</span>
                    {evs.length > 0 && (
                      <>
                        <span className="flex gap-0.5 sm:hidden">{evs.slice(0, 3).map((e) => <span key={e.id} className={cn("size-1.5 rounded-full", tag(e).dot)} />)}</span>
                        <span className="hidden w-full space-y-0.5 sm:block">
                          {evs.slice(0, 2).map((e) => (
                            <span key={e.id} className={cn("block truncate rounded px-1 py-0.5 text-left text-[10px] ring-1", tag(e).cls)}>{e.title || "Sem título"}</span>
                          ))}
                          {evs.length > 2 && <span className="block text-[10px] text-fg-muted">+{evs.length - 2}</span>}
                        </span>
                      </>
                    )}
                  </button>
                );
              })}
            </div>
          )}
        </section>

        <section className="animate-fade-up min-w-0" style={{ "--i": 1 } as React.CSSProperties}>
          <h2 className="mb-3 text-lg font-semibold">
            {selected ? new Date(cursor.getFullYear(), cursor.getMonth(), Number(selected.split("-")[2])).toLocaleDateString("pt-BR", { day: "numeric", month: "long" }) : "Próximas publicações"}
          </h2>
          {loading ? <Skeleton className="h-40" /> : !list.length ? (
            <div className="rounded-2xl border border-dashed border-line p-6 text-center text-sm text-fg-muted">
              <CalendarDays className="mx-auto mb-2 size-6 text-brand-light" />
              {selected ? "Nenhuma publicação neste dia." : "Nada agendado. Agende publicações no Estúdio YouTube."}
            </div>
          ) : (
            <ul className="space-y-2">
              {list.map((p, i) => (
                <li key={p.id} style={{ "--i": i } as React.CSSProperties} className="lift animate-fade-up flex gap-3 rounded-2xl border border-line bg-card p-3">
                  <span className="flex aspect-video w-20 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-bg2 ring-1 ring-line">
                    {p.thumbnail_url ? <img src={p.thumbnail_url} alt="" loading="lazy" className="size-full object-cover" /> /* eslint-disable-line @next/next/no-img-element */ : <PlaySquare className="size-4 text-fg-muted" />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{p.title || "Sem título"}</span>
                    <span className="block text-xs text-fg-muted">{formatDateTime(when(p))}{p.channel ? ` · ${p.channel.title}` : ""}</span>
                    <span className="mt-1 flex items-center gap-2">
                      <span className={cn("rounded-full px-2 py-0.5 text-[10px] font-medium ring-1", tag(p).cls)}>{STATUS_DETAIL[p.status] ?? tag(p).label}</span>
                      {p.youtube_url && <a href={p.youtube_url} target="_blank" rel="noreferrer" className="text-xs text-brand-light hover:underline"><ExternalLink className="inline size-3" /> Abrir</a>}
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
