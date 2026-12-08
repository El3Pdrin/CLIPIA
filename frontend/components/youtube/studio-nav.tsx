"use client";
import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  ChevronDown,
  Clapperboard,
  Film,
  Layers,
  LayoutGrid,
  Lightbulb,
  ListChecks,
  Palette,
  Tv,
} from "lucide-react";
import { cn } from "@/lib/utils";

/** Seções do Estúdio. `ready: false` = ainda não implementada (exibida desabilitada, sem link). */
export const STUDIO_SECTIONS = [
  { href: "/app/youtube", label: "Visão Geral", icon: LayoutGrid, ready: true, group: null },
  { href: "/app/youtube/ideias", label: "Caçador de Ideias", icon: Lightbulb, ready: true, group: "Planejar" },
  { href: "/app/youtube/moldes", label: "Moldes", icon: Layers, ready: true, group: "Planejar" },
  { href: "/app/youtube/canais", label: "Meus Canais", icon: Tv, ready: true, group: "Preparar" },
  { href: "/app/youtube/estilos", label: "Estilos de Edição", icon: Palette, ready: true, group: "Preparar" },
  { href: "/app/youtube/produzir", label: "Produzir Vídeo", icon: Clapperboard, ready: true, group: "Produzir" },
  { href: "/app/youtube/lote", label: "Produções em Lote", icon: Film, ready: true, group: "Produzir" },
  { href: "/app/youtube/publicacoes", label: "Fila de Publicação", icon: ListChecks, ready: true, group: "Analisar e publicar" },
  { href: "/app/youtube/analytics", label: "Analytics", icon: BarChart3, ready: true, group: "Analisar e publicar" },
] as const;

type Section = (typeof STUDIO_SECTIONS)[number];
const GROUPS = ["Planejar", "Preparar", "Produzir", "Analisar e publicar"] as const;
const isActive = (s: Section, p: string) => (s.href === "/app/youtube" ? p === s.href : p === s.href || p.startsWith(`${s.href}/`));

function Item({ s, active, onNavigate, block }: { s: Section; active: boolean; onNavigate?: () => void; block?: boolean }) {
  return (
    <Link href={s.href} onClick={onNavigate} aria-current={active ? "page" : undefined}
      className={cn("flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-light/60",
        block ? "w-full py-2.5 text-left" : "whitespace-nowrap",
        active ? "bg-brand/20 text-fg ring-1 ring-brand/40" : "text-fg-muted hover:bg-card hover:text-fg")}>
      <s.icon className={cn("size-4 shrink-0", active && "text-brand-light")} />
      {s.label}
    </Link>
  );
}

export function StudioNav() {
  const pathname = usePathname() ?? "";
  const [open, setOpen] = React.useState(false);
  const current = STUDIO_SECTIONS.find((s) => isActive(s, pathname)) ?? STUDIO_SECTIONS[0];
  const overview = STUDIO_SECTIONS[0];
  return (
    <nav aria-label="Seções do Estúdio YouTube" className="border-b border-line pb-3">
      {/* Desktop/notebook: grupos lado a lado, quebrando linha quando faltar espaço (nada escondido). */}
      <div className="hidden flex-wrap items-end gap-x-5 gap-y-3 md:flex">
        <Item s={overview} active={isActive(overview, pathname)} />
        {GROUPS.map((g) => (
          <div key={g} className="flex flex-col gap-1">
            <span className="px-2.5 text-[10px] font-semibold uppercase tracking-wider text-fg-muted/70">{g}</span>
            <div className="flex gap-1">
              {STUDIO_SECTIONS.filter((s) => s.group === g).map((s) => <Item key={s.href} s={s} active={isActive(s, pathname)} />)}
            </div>
          </div>
        ))}
      </div>
      {/* Celular: seletor explícito com todas as seções agrupadas. */}
      <div className="md:hidden">
        <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-controls="studio-sections"
          className="flex w-full items-center justify-between rounded-xl border border-line bg-card px-3 py-2.5 text-sm transition-colors hover:border-brand/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand">
          <span className="flex items-center gap-2">
            <current.icon className="size-4 text-brand-light" />
            <span className="text-fg-muted">Estúdio:</span> <span className="font-medium">{current.label}</span>
          </span>
          <ChevronDown className={cn("size-4 text-fg-muted transition-transform duration-200", open && "rotate-180")} />
        </button>
        {open && (
          <div id="studio-sections" className="animate-fade-up mt-2 space-y-3 rounded-xl border border-line bg-card p-3">
            <Item s={overview} active={isActive(overview, pathname)} onNavigate={() => setOpen(false)} block />
            {GROUPS.map((g) => (
              <div key={g}>
                <p className="mb-1 px-2.5 text-[10px] font-semibold uppercase tracking-wider text-fg-muted/70">{g}</p>
                <div className="grid grid-cols-2 gap-1">
                  {STUDIO_SECTIONS.filter((s) => s.group === g).map((s) => (
                    <Item key={s.href} s={s} active={isActive(s, pathname)} onNavigate={() => setOpen(false)} block />
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </nav>
  );
}
