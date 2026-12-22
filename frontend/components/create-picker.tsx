"use client";
import * as React from "react";
import Link from "next/link";
import { ArrowRight, Box, Clapperboard, Factory, Lock, PlaySquare, type LucideIcon } from "lucide-react";
import { useAccess } from "@/hooks/use-credits";
import type { ToolKey } from "@/lib/types";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Art, type ArtVariant } from "@/components/landing/art";
import { cn } from "@/lib/utils";

export interface CreationTool {
  key: string;
  href: string | null;
  label: string;
  desc: string;
  purpose: string;
  icon: LucideIcon;
  /** Ilustração do cartão (arte vetorial da marca, não é produção de usuário). */
  art: ArtVariant;
  /** Ferramenta exigida pelo plano (indicação visual; o backend bloqueia as operações). */
  tool?: ToolKey;
  /** Recurso relacionado já disponível, oferecido enquanto a ferramenta não existe. */
  alt?: { href: string; label: string };
}

/** Ferramentas de criação da CLIPIA — cada uma aponta para o fluxo que já existe. */
export const CREATION_TOOLS: CreationTool[] = [
  { key: "clips", href: "/app/clips", label: "AI Clips", desc: "Criar cortes de vídeos.", purpose: "Vídeo longo → cortes curtos", icon: Clapperboard, art: "editor", tool: "clips" },
  { key: "stories", href: "/app/stories", label: "AI Video 3D", desc: "Criar vídeos animados em 3D.", purpose: "Ideia → história animada", icon: Box, art: "fantasy", tool: "stories" },
  { key: "youtube", href: "/app/youtube", label: "Estúdio YouTube", desc: "Criar conteúdo para YouTube.", purpose: "Roteiro, cenas, thumbnail e publicação", icon: PlaySquare, art: "podcast", tool: "youtube_basic" },
  {
    key: "factory", href: null, label: "AI Video Factory", desc: "Uma ideia transformada em vários formatos.", purpose: "Em breve",
    icon: Factory, art: "story", alt: { href: "/app/youtube/lote", label: "Produções em Lote do Estúdio YouTube" },
  },
];

/** `showcase`: cartão grande de vitrine (dashboard); padrão: linha com miniatura (modal). */
export function ToolCard({ tool, onNavigate, showcase }: { tool: CreationTool; onNavigate?: () => void; showcase?: boolean }) {
  const Icon = tool.icon;
  const access = useAccess().data;
  const locked = !!(tool.tool && access?.enforced && !access.tools.includes(tool.tool));
  const pill = "flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full bg-black/60 px-2 py-0.5 text-[11px] text-fg-muted ring-1 ring-line";
  const badges = (
    <>
      {!tool.href && <span className={pill}>Em breve</span>}
      {locked && <span className={pill}><Lock className="size-3" /> Upgrade</span>}
    </>
  );
  const alt = tool.alt && (
    <Link href={tool.alt.href} onClick={onNavigate} className="mt-2 block text-xs font-medium text-brand hover:underline">
      Disponível agora: {tool.alt.label} →
    </Link>
  );
  const focus = "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand";
  const image = (
    <span className={cn("absolute inset-0 transition-transform duration-500 ease-[var(--ease-out-soft)]", tool.href ? "group-hover:scale-[1.04]" : "opacity-40 grayscale")}>
      <Art variant={tool.art} />
    </span>
  );
  const body = showcase ? (
    <>
      {image}
      <span aria-hidden className="absolute inset-0 bg-gradient-to-t from-bg from-20% via-bg/80 via-45% to-transparent to-75%" />
      <span aria-hidden className="absolute inset-x-0 top-0 h-20 bg-gradient-to-b from-bg/90 to-transparent" />
      <span className="absolute inset-x-4 top-4 flex items-start justify-between gap-2">
        <span className={cn("flex size-10 items-center justify-center rounded-[10px]", tool.href ? "bg-brand text-on-brand" : "bg-black/60 text-fg-muted ring-1 ring-line")}>
          <Icon className="size-5" />
        </span>
        <span className="flex gap-1.5">{badges}</span>
      </span>
      <span className="relative mt-auto block p-5">
        <span className="flex items-center justify-between gap-3">
          <span className="text-[19px] font-semibold tracking-tight">{tool.label}</span>
          {tool.href && <ArrowRight className="size-5 shrink-0 text-fg-muted transition-[transform,color] duration-200 group-hover:translate-x-1 group-hover:text-brand" />}
        </span>
        <span className="mt-1 block text-sm text-fg-muted">{tool.desc}</span>
        {alt}
      </span>
    </>
  ) : (
    <>
      <span className="relative size-[72px] shrink-0 overflow-hidden rounded-xl bg-bg">{image}</span>
      <span className="min-w-0 flex-1">
        <span className="flex flex-wrap items-center gap-2">
          <span className="font-semibold">{tool.label}</span>
          {badges}
        </span>
        <span className="mt-0.5 block text-sm text-fg-muted">{tool.desc}</span>
        {tool.href && <span className="mt-1.5 block text-xs text-fg-subtle">{tool.purpose}</span>}
        {alt}
      </span>
      {tool.href && <ArrowRight className="mt-1 size-4 shrink-0 text-fg-muted transition-transform duration-200 group-hover:translate-x-0.5 group-hover:text-brand" />}
    </>
  );
  const cls = cn("group relative", showcase
    ? "flex h-[230px] flex-col overflow-hidden rounded-2xl border sm:h-[280px] xl:h-[330px]"
    : "flex h-full items-start gap-3.5 rounded-xl border p-3 text-left");
  return tool.href ? (
    <Link href={tool.href} onClick={onNavigate} className={cn(cls, "lift border-line bg-bg2", focus)}>{body}</Link>
  ) : (
    <div className={cn(cls, "border-line-soft bg-bg-alt")} aria-disabled="true">{body}</div>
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
