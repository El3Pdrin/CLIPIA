"use client";
import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Check, Pencil, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { ProjectStatusBadge } from "@/components/status-badge";
import { ErrorAlert } from "@/components/api-error";
import { ClipsView } from "@/components/clips/clips-view";
import { StoryView } from "@/components/stories/story-view";
import { ProjectCommunityPanel } from "@/components/community/project-community-panel";
import { useProject, useRenameProject } from "@/hooks/use-projects";

export default function ProjectDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params?.id;
  const { data, isLoading, error } = useProject(id);
  const router = useRouter();
  React.useEffect(() => {
    if (data?.type === "youtube") router.replace(`/app/youtube/produzir/${data.id}`);
  }, [data, router]);
  const rename = useRenameProject(id ?? "");
  const [editing, setEditing] = React.useState(false);
  const [title, setTitle] = React.useState("");

  if (isLoading) return <Skeleton className="h-96 w-full" />;
  if (error || !data) return <ErrorAlert error={error ?? new Error("Projeto não encontrado.")} />;
  const origin = data.settings?.origin as { type?: string; project_id?: string } | undefined;

  return (
    <div>
      <Link href="/app/projetos" className="mb-4 inline-flex items-center gap-1 text-sm text-fg-muted hover:text-fg">
        <ArrowLeft className="size-4" /> Meus projetos
      </Link>
      <div className="mb-6 flex flex-wrap items-center gap-3">
        {editing ? (
          <form
            className="flex items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (title.trim()) rename.mutate(title.trim(), { onSuccess: () => setEditing(false) });
            }}
          >
            <Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} className="w-72" aria-label="Título do projeto" />
            <Button type="submit" size="icon" loading={rename.isPending} aria-label="Salvar título">
              <Check />
            </Button>
            <Button type="button" variant="ghost" size="icon" onClick={() => setEditing(false)} aria-label="Cancelar">
              <X />
            </Button>
          </form>
        ) : (
          <>
            <h1 className="text-2xl font-semibold tracking-tight">{data.title}</h1>
            <Button
              variant="ghost"
              size="icon"
              className="size-8"
              onClick={() => {
                setTitle(data.title);
                setEditing(true);
              }}
              aria-label="Renomear projeto"
            >
              <Pencil />
            </Button>
          </>
        )}
        <ProjectStatusBadge status={data.status} />
        <span className="text-sm text-fg-muted">{data.type === "clips" ? "Clipes" : "Vídeo 3D"}</span>
      </div>
      {rename.error && <ErrorAlert error={rename.error} className="mb-4" />}
      {origin?.type === "youtube" && (
        <p className="mb-4 text-sm text-fg-muted">
          Criado a partir de uma <Link href={`/app/youtube/produzir/${origin.project_id}`} className="text-brand-light underline">produção do Estúdio YouTube</Link>; o vídeo foi reaproveitado sem novo envio.
        </p>
      )}
      <ProjectCommunityPanel project={data} />
      {data.type === "clips" ? <ClipsView project={data} /> : <StoryView project={data} />}
    </div>
  );
}
