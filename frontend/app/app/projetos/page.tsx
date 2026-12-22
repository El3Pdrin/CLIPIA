"use client";
import * as React from "react";
import Link from "next/link";
import { FolderOpen, LayoutGrid, List, Plus, Search } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Input } from "@/components/ui/input";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState } from "@/components/empty-state";
import { ErrorAlert } from "@/components/api-error";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ProjectCard } from "@/components/projects/project-card";
import { toast } from "@/components/ui/toast";
import { useDeleteProject, useProjects } from "@/hooks/use-projects";
import type { Project } from "@/lib/types";
import { PROJECT_STATUS_GROUP } from "@/lib/constants";

export default function ProjectsPage() {
  const [type, setType] = React.useState<"all" | "clips" | "stories" | "youtube">("all");
  const list = useProjects(type === "all" ? undefined : type, 100);
  const del = useDeleteProject();
  const [target, setTarget] = React.useState<Project | null>(null);
  const [q, setQ] = React.useState("");
  const [sort, setSort] = React.useState<"recent" | "old" | "name">("recent");
  const [view, setView] = React.useState<"grid" | "list">("grid");
  const [group, setGroup] = React.useState<"todos" | "andamento" | "concluido" | "falha">("todos");
  const items = React.useMemo(() => {
    const term = q.trim().toLowerCase();
    const arr = (list.data?.items ?? []).filter((p) => (!term || p.title.toLowerCase().includes(term))
      && (group === "todos" || PROJECT_STATUS_GROUP[p.status] === group));
    return arr.sort((a, b) => sort === "name" ? a.title.localeCompare(b.title, "pt-BR")
      : (sort === "old" ? 1 : -1) * (+new Date(a.updated_at) - +new Date(b.updated_at)));
  }, [list.data, q, sort, group]);
  return (
    <div>
      <PageHeader
        title="Meus Projetos"
        description="Seus projetos privados de Clipes, Vídeos 3D e Estúdio YouTube."
        actions={
          <>
            <Button asChild variant="secondary">
              <Link href="/app/clips">
                <Plus /> Clipes
              </Link>
            </Button>
            <Button asChild variant="secondary">
              <Link href="/app/stories">
                <Plus /> Vídeo 3D
              </Link>
            </Button>
            <Button asChild>
              <Link href="/app/youtube/produzir">
                <Plus /> Vídeo para YouTube
              </Link>
            </Button>
          </>
        }
      />
      <div className="mb-6 flex flex-col gap-3 2xl:flex-row 2xl:items-center 2xl:justify-between">
      <Tabs value={type} onValueChange={(v) => setType(v as typeof type)}>
        <TabsList className="h-auto flex-wrap justify-start">
          <TabsTrigger value="all">Todos</TabsTrigger>
          <TabsTrigger value="clips">Clipes</TabsTrigger>
          <TabsTrigger value="stories">Vídeos 3D</TabsTrigger>
          <TabsTrigger value="youtube">Estúdio YouTube</TabsTrigger>
        </TabsList>
      </Tabs>
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-0 flex-1 sm:w-56 sm:flex-none">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-fg-muted" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar projetos" aria-label="Buscar projetos" className="pl-9" />
          </div>
          <select value={group} onChange={(e) => setGroup(e.target.value as typeof group)} aria-label="Filtrar por situação"
            className="h-11 rounded-[10px] border border-line bg-bg2 px-3 text-sm text-fg transition-colors hover:border-[#3a3a3a] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand">
            <option value="todos">Todas as situações</option>
            <option value="andamento">Em andamento</option>
            <option value="concluido">Concluídos</option>
            <option value="falha">Com falha</option>
          </select>
          <select value={sort} onChange={(e) => setSort(e.target.value as typeof sort)} aria-label="Ordenar"
            className="h-11 rounded-[10px] border border-line bg-bg2 px-3 text-sm text-fg transition-colors hover:border-[#3a3a3a] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand">
            <option value="recent">Mais recentes</option>
            <option value="old">Mais antigos</option>
            <option value="name">Nome (A–Z)</option>
          </select>
          <div className="flex rounded-xl border border-line bg-card p-0.5" role="group" aria-label="Modo de exibição">
            {([["grid", LayoutGrid, "Grade"], ["list", List, "Lista"]] as const).map(([v, Icon, label]) => (
              <button key={v} type="button" onClick={() => setView(v)} aria-pressed={view === v} title={label} aria-label={label}
                className={`rounded-lg p-2 transition-all duration-200 ${view === v ? "bg-card-2 text-brand" : "text-fg-muted hover:text-fg"}`}>
                <Icon className="size-4" />
              </button>
            ))}
          </div>
        </div>
      </div>
      {list.error && <ErrorAlert error={list.error} />}
      {list.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-56" />
          ))}
        </div>
      ) : items.length ? (
        <div className={view === "grid" ? "grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4" : "space-y-2"}>
          {items.map((p, i) => (
            <div key={p.id} className="animate-fade-up min-w-0" style={{ "--i": Math.min(i, 12) } as React.CSSProperties}>
              <ProjectCard project={p} onDelete={setTarget} layout={view} />
            </div>
          ))}
        </div>
      ) : (
        !list.error && <EmptyState icon={FolderOpen} title="Nenhum projeto encontrado" description={q || group !== "todos" ? "Nenhum projeto corresponde aos filtros." : "Crie um novo projeto de Clipes ou Vídeo 3D."} />
      )}
      <ConfirmDialog
        open={!!target}
        onOpenChange={(v) => !v && setTarget(null)}
        title="Excluir projeto?"
        description={target ? `"${target.title}" será removido da sua lista. Esta ação não pode ser desfeita pelo painel.` : undefined}
        confirmLabel="Excluir"
        destructive
        loading={del.isPending}
        onConfirm={() =>
          target &&
          del.mutate(target.id, {
            onSuccess: () => {
              toast.success("Projeto excluído.");
              setTarget(null);
            },
            onError: (e) => toast.error("Não foi possível excluir", e.message),
          })
        }
      />
    </div>
  );
}
