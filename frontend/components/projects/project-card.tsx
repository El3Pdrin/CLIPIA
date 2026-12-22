"use client";
import Link from "next/link";
import { Box, Clapperboard, Trash2, TvMinimalPlay } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { ProjectStatusBadge } from "@/components/status-badge";
import { formatCredits, formatDate } from "@/lib/format";
import type { Project } from "@/lib/types";

const YT_STATUS: Record<string, string> = {
  draft: "YouTube: rascunho", in_review: "YouTube: em revisão", awaiting_approval: "YouTube: aguardando confirmação",
  approved: "YouTube: confirmado", scheduled: "YouTube: agendado", preparing: "YouTube: preparando", uploading: "YouTube: enviando",
  published: "Publicado no YouTube", failed: "YouTube: falha no envio", cancelled: "YouTube: cancelado",
};

function formatDuration(s: number) {
  const t = Math.round(s);
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
}

export const projectHref = (p: Pick<Project, "id" | "type">) => (p.type === "youtube" ? `/app/youtube/produzir/${p.id}` : `/app/projetos/${p.id}`);

export function ProjectCard({ project, onDelete, layout = "grid" }: { project: Project; onDelete?: (p: Project) => void; layout?: "grid" | "list" }) {
  const Icon = project.type === "clips" ? Clapperboard : project.type === "youtube" ? TvMinimalPlay : Box;
  const label = project.type === "clips" ? "Clipes" : project.type === "youtube" ? "Estúdio YouTube" : "Vídeo 3D";
  const href = projectHref(project);
  if (layout === "list") {
    return (
      <Card className="lift group relative flex items-center gap-3 p-2.5 pr-12">
        <Link href={href} className="flex min-w-0 flex-1 items-center gap-3 focus-visible:outline-none">
          <span className="relative flex aspect-video w-24 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-gradient-to-br from-card-2 to-bg-alt sm:w-32">
            {project.thumbnail_url
              ? <img src={project.thumbnail_url} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover" /> // eslint-disable-line @next/next/no-img-element
              : <Icon className="size-6 text-fg-subtle" />}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate font-medium">{project.title}</span>
            <span className="block truncate text-xs text-fg-muted">{label} · {formatDate(project.updated_at)}{project.channel ? ` · ${project.channel}` : ""}</span>
          </span>
          <span className="hidden shrink-0 sm:block"><ProjectStatusBadge status={project.status} /></span>
        </Link>
        {onDelete && (
          <Button variant="ghost" size="icon" className="absolute right-2 top-1/2 size-8 -translate-y-1/2" onClick={() => onDelete(project)} aria-label={`Excluir ${project.title}`}>
            <Trash2 />
          </Button>
        )}
      </Card>
    );
  }
  return (
    <Card className="lift group relative overflow-hidden">
      <Link href={href} className="block">
        <div className="relative flex aspect-video items-center justify-center overflow-hidden bg-gradient-to-br from-card-2 to-bg-alt">
          {project.thumbnail_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={project.thumbnail_url} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover transition-transform duration-500 group-hover:scale-[1.04]" />
          ) : (
            <Icon className="size-10 text-fg-subtle transition-colors duration-300 group-hover:text-brand" />
          )}
          <span className="absolute left-3 top-3 rounded-full bg-black/70 px-2.5 py-1 text-[11px] font-medium backdrop-blur">{label}</span>
          {!!project.duration_seconds && (
            <span className="absolute bottom-2 right-2 rounded bg-black/70 px-1.5 py-0.5 text-xs tabular-nums">{formatDuration(project.duration_seconds)}</span>
          )}
        </div>
        <div className="p-4">
          <p className="truncate text-[15px] font-semibold tracking-tight">{project.title}</p>
          {project.channel && <p className="truncate text-xs text-fg-muted">{project.channel}</p>}
          <div className="mt-2 flex items-center justify-between gap-2">
            <ProjectStatusBadge status={project.status} />
            <span className="text-xs text-fg-muted">{formatDate(project.updated_at)}</span>
          </div>
          {(project.credits_used !== undefined || project.youtube_status || project.community_published) && (
            <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-fg-muted">
              {project.credits_used !== undefined && <span>{formatCredits(project.credits_used)} {project.credits_used === 1 ? "usado" : "usados"}</span>}
              {!!project.files && <span>{project.files} arquivo(s)</span>}
              {project.youtube_status && YT_STATUS[project.youtube_status] && <span className="text-brand-light">{YT_STATUS[project.youtube_status]}</span>}
              {project.community_published && <span>Na Comunidade</span>}
            </div>
          )}
        </div>
      </Link>
      {onDelete && (
        <Button
          variant="ghost"
          size="icon"
          className="absolute right-2 top-2 size-8 bg-black/40 opacity-100 sm:opacity-0 sm:group-hover:opacity-100"
          onClick={() => onDelete(project)}
          aria-label={`Excluir ${project.title}`}
        >
          <Trash2 />
        </Button>
      )}
    </Card>
  );
}
