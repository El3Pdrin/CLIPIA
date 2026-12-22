"use client";
import { Box } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/empty-state";
import { ErrorAlert } from "@/components/api-error";
import { ProjectCard } from "@/components/projects/project-card";
import { useProjects } from "@/hooks/use-projects";

/** Projetos de Vídeo 3D do usuário (dados reais, mesma consulta de Meus Projetos). */
export function StoryHistory() {
  const list = useProjects("stories");
  return (
    <section className="mt-14" aria-labelledby="historico-3d">
      <h2 id="historico-3d" className="section-title mb-4">Seus vídeos 3D</h2>
      {list.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((i) => <Skeleton key={i} className="h-56" />)}
        </div>
      ) : list.error ? <ErrorAlert error={list.error} /> : list.data?.items.length ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {list.data.items.map((p) => <ProjectCard key={p.id} project={p} />)}
        </div>
      ) : (
        <EmptyState icon={Box} title="Nenhum vídeo 3D ainda" description="Descreva sua história acima para criar o primeiro roteiro." />
      )}
    </section>
  );
}
