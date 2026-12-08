"use client";
import * as React from "react";
import Link from "next/link";
import { Library } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { NativeSelect } from "@/components/ui/select";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState } from "@/components/empty-state";
import { ErrorAlert } from "@/components/api-error";
import { ProjectCard } from "@/components/projects/project-card";
import { useLibraryAssets, useProjects } from "@/hooks/use-projects";
import { formatDate } from "@/lib/format";
import type { LibraryAsset } from "@/lib/types";

/** Categorias: projetos (com filtros de situação) ou arquivos avulsos (thumbnails, narrações, cenas). */
const CATEGORIES: Record<string, { label: string; type?: string; hasScript?: boolean; asset?: string }> = {
  all: { label: "Todos" },
  youtube: { label: "Vídeos do YouTube", type: "youtube" },
  scripts: { label: "Roteiros", hasScript: true },
  thumbnails: { label: "Thumbnails", asset: "thumbnails" },
  narrations: { label: "Narrações", asset: "narrations" },
  scenes: { label: "Cenas", asset: "scenes" },
  stories: { label: "Vídeos 3D", type: "stories" },
  clips: { label: "Clipes", type: "clips" },
};
const FILTERS: Record<string, { label: string; status?: string; published?: boolean; youtube?: string }> = {
  all: { label: "Todos" },
  processing: { label: "Em andamento", status: "processing" },
  completed: { label: "Concluídos", status: "completed" },
  failed: { label: "Com falha", status: "failed" },
  yt_published: { label: "Publicados no YouTube", youtube: "published" },
  yt_scheduled: { label: "Agendados no YouTube", youtube: "scheduled" },
  yt_unpublished: { label: "Não publicados no YouTube", youtube: "unpublished" },
  published: { label: "Publicados na Comunidade", published: true },
  unpublished: { label: "Fora da Comunidade", published: false },
};
const PAGE = 24;
const TYPE_LABEL: Record<string, string> = { youtube: "Estúdio YouTube", clips: "Clipes", stories: "Vídeo 3D" };

function projectHref(p: LibraryAsset["project"]) {
  return p.type === "youtube" ? `/app/youtube/produzir/${p.id}` : `/app/projetos/${p.id}`;
}

function AssetCard({ a }: { a: LibraryAsset }) {
  const kind = a.content_type.split("/")[0];
  return (
    <div className="overflow-hidden rounded-2xl border border-line bg-card">
      <div className="flex aspect-video items-center justify-center bg-bg">
        {kind === "image" ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={a.url} alt="" className="h-full w-full object-cover" />
        ) : kind === "video" ? (
          <video src={a.url} controls preload="metadata" className="h-full w-full bg-black object-contain" />
        ) : (
          <audio src={a.url} controls preload="none" className="w-11/12" />
        )}
      </div>
      <div className="space-y-1 p-3 text-sm">
        <Link href={projectHref(a.project)} className="block truncate font-medium hover:text-brand-light">{a.project.title}</Link>
        <div className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
          <span>{TYPE_LABEL[a.project.type] ?? a.project.type}</span>
          {a.scene_index !== null && <span>· Cena {a.scene_index + 1}</span>}
          <span>· {formatDate(a.created_at)}</span>
          {a.is_mock && <Badge variant="secondary">demonstração</Badge>}
        </div>
      </div>
    </div>
  );
}

function Grid({ children }: { children: React.ReactNode }) {
  return <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">{children}</div>;
}

function Loading() {
  return <Grid>{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-56" />)}</Grid>;
}

function More({ shown, total, fetching, onMore }: { shown: number; total: number; fetching: boolean; onMore: () => void }) {
  if (shown >= total) return null;
  return (
    <div className="mt-6 flex justify-center">
      <Button variant="secondary" onClick={onMore} disabled={fetching}>{fetching ? "Carregando..." : "Carregar mais"}</Button>
    </div>
  );
}

export default function LibraryPage() {
  const [cat, setCat] = React.useState("all");
  const [filter, setFilter] = React.useState("all");
  const [limit, setLimit] = React.useState(PAGE);
  const c = CATEGORIES[cat];
  const f = FILTERS[filter];
  const projects = useProjects(c.type, limit, 0, f.status, f.published,
    { youtube: f.youtube, has_script: c.hasScript, enabled: !c.asset });
  const assets = useLibraryAssets(c.asset, limit);
  const list = c.asset ? assets : projects;
  const total = list.data?.total ?? 0;
  return (
    <div>
      <PageHeader title="Biblioteca" description="Seus arquivos e resultados prontos (vídeos, clipes, thumbnails, narrações e cenas), organizados por tipo. Para editar ou continuar um trabalho, use Meus Projetos." actions={<Button asChild variant="outline"><Link href="/app/projetos">Meus Projetos</Link></Button>} />
      <div className="mb-6 space-y-3">
        <Tabs value={cat} onValueChange={(v) => { setCat(v); setLimit(PAGE); }}>
          <TabsList className="h-auto flex-wrap justify-start">
            {Object.entries(CATEGORIES).map(([k, v]) => <TabsTrigger key={k} value={k}>{v.label}</TabsTrigger>)}
          </TabsList>
        </Tabs>
        {!c.asset && (
          <label className="flex items-center gap-2 text-sm text-fg-muted">Situação
            <NativeSelect value={filter} onChange={(e) => { setFilter(e.target.value); setLimit(PAGE); }} className="w-56">
              {Object.entries(FILTERS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
            </NativeSelect>
          </label>
        )}
      </div>
      {list.error && <ErrorAlert error={list.error} />}
      {list.isLoading ? <Loading /> : !total ? (
        !list.error && <EmptyState icon={Library} title="Nada por aqui" description="Nenhum arquivo corresponde a este filtro. Os resultados aparecem aqui quando suas criações são concluídas." />
      ) : c.asset ? (
        <>
          <Grid>{(assets.data?.items ?? []).map((a) => <AssetCard key={a.id} a={a} />)}</Grid>
          <More shown={assets.data?.items.length ?? 0} total={total} fetching={assets.isFetching} onMore={() => setLimit((l) => l + PAGE)} />
        </>
      ) : (
        <>
          <Grid>{(projects.data?.items ?? []).map((p) => <ProjectCard key={p.id} project={p} />)}</Grid>
          <More shown={projects.data?.items.length ?? 0} total={total} fetching={projects.isFetching} onMore={() => setLimit((l) => l + PAGE)} />
        </>
      )}
    </div>
  );
}
