"use client";
import * as React from "react";
import Link from "next/link";
import { ArrowRight, Box, Clapperboard, Factory, Lock, PlaySquare, type LucideIcon } from "lucide-react";
import { useAccess } from "@/hooks/use-credits";
import type { ToolKey } from "@/lib/types";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

export interface CreationTool {
  key: string;
  href: string | null;
  label: string;
  desc: string;
  purpose: string;
  icon: LucideIcon;
  /** Ferramenta exigida pelo plano (indicação visual; o backend bloqueia as operações). */
  tool?: ToolKey;
  /** Recurso relacionado já disponível, oferecido enquanto a ferramenta não existe. */
  alt?: { href: string; label: string };
}

/** Ferramentas de criação da CLIPIA — cada uma aponta para o fluxo que já existe. */
export const CREATION_TOOLS: CreationTool[] = [
  { key: "clips", href: "/app/clips", label: "AI Clips", desc: "Criar cortes de vídeos.", purpose: "Vídeo longo → cortes curtos", icon: Clapperboard, tool: "clips" },
  { key: "stories", href: "/app/stories", label: "AI Video 3D", desc: "Criar vídeos animados em 3D.", purpose: "Ideia → história animada", icon: Box, tool: "stories" },
  { key: "youtube", href: "/app/youtube", label: "Estúdio YouTube", desc: "Criar conteúdo para YouTube.", purpose: "Roteiro, cenas, thumbnail e publicação", icon: PlaySquare, tool: "youtube_basic" },
  {
    key: "factory", href: null, label: "AI Video Factory", desc: "Uma ideia transformada em vários formatos.", purpose: "Em breve",
    icon: Factory, alt: { href: "/app/youtube/lote", label: "Produções em Lote do Estúdio YouTube" },
  },
];

export function ToolCard({ tool, onNavigate, compact }: { tool: CreationTool; onNavigate?: () => void; compact?: boolean }) {
  const Icon = tool.icon;
  const access = useAccess().data;
  const locked = !!(tool.tool && access?.enforced && !access.tools.includes(tool.tool));
  const body = (
    <>
      <span className={cn("flex size-11 shrink-0 items-center justify-center rounded-xl text-white shadow-lg transition-transform duration-200 group-hover:scale-105",
        tool.href ? "bg-gradient-to-br from-brand to-brand-2 shadow-brand/30" : "bg-card-2 text-fg-muted shadow-none ring-1 ring-line")}>
        <Icon className="size-5" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-2">
          <span className="font-semibold">{tool.label}</span>
          {!tool.href && <span className="shrink-0 whitespace-nowrap rounded-full bg-card-2 px-1.5 py-0.5 text-[10px] text-fg-muted ring-1 ring-line">Em breve</span>}
          {locked && (
            <span className="flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full bg-card-2 px-1.5 py-0.5 text-[10px] text-fg-muted ring-1 ring-line">
              <Lock className="size-3" /> Upgrade
            </span>
          )}
        </span>
        <span className="mt-0.5 block text-sm text-fg-muted">{tool.desc}</span>
        {!compact && tool.href && <span className="mt-2 inline-block rounded-full bg-brand/10 px-2 py-0.5 text-[11px] text-brand-light ring-1 ring-brand/20">{tool.purpose}</span>}
        {tool.alt && (
          <Link href={tool.alt.href} onClick={onNavigate} className="mt-2 block text-xs text-brand-light hover:underline">
            Disponível agora: {tool.alt.label} →
          </Link>
        )}
      </span>
      {tool.href && <ArrowRight className="mt-1 size-4 shrink-0 text-fg-muted transition-transform duration-200 group-hover:translate-x-0.5 group-hover:text-brand-light" />}
    </>
  );
  const cls = "group flex items-start gap-3 rounded-2xl border p-4 text-left";
  return tool.href ? (
    <Link href={tool.href} onClick={onNavigate}
      className={cn(cls, "lift border-line bg-card focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand")}>
      {body}
    </Link>
  ) : (
    <div className={cn(cls, "border-dashed border-line bg-card/50")} aria-disabled="true">{body}</div>
  );
}

export function CreatePicker({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const close = () => onOpenChange(false);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Começar uma criação</DialogTitle>
          <DialogDescription>Escolha a ferramenta para continuar. Cada uma abre o fluxo de criação que você já conhece.</DialogDescription>
        </DialogHeader>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {CREATION_TOOLS.map((t, i) => (
            <div key={t.key} className="animate-fade-up" style={{ "--i": i } as React.CSSProperties}>
              <ToolCard tool={t} onNavigate={close} />
            </div>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  );
}
