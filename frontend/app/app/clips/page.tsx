"use client";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Clapperboard, Plus } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { FieldError, Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/empty-state";
import { ErrorAlert } from "@/components/api-error";
import { ProjectCard } from "@/components/projects/project-card";
import { useCreateProject, useProjects } from "@/hooks/use-projects";

const schema = z.object({ title: z.string().trim().min(1, "Dê um nome ao projeto").max(200) });

export default function ClipsPage() {
  const router = useRouter();
  const create = useCreateProject();
  const list = useProjects("clips");
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema), defaultValues: { title: "" } });
  const onSubmit = handleSubmit(async (v) => {
    try {
      const p = await create.mutateAsync({ type: "clips", title: v.title });
      router.push(`/app/projetos/${p.id}`);
    } catch {
      /* ErrorAlert */
    }
  });
  return (
    <div>
      <PageHeader title="Criar Clipes" description="Transforme vídeos longos em cortes curtos com legendas e reenquadramento automático." />
      <Card className="p-6">
        <form onSubmit={onSubmit} noValidate className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="flex flex-1 flex-col gap-2">
            <Label htmlFor="title">Nome do projeto</Label>
            <Input id="title" placeholder="Ex.: Cortes da Live de GTA RP" {...register("title")} />
            <FieldError message={formState.errors.title?.message} />
          </div>
          <Button type="submit" loading={create.isPending}>
            <Plus /> Criar projeto
          </Button>
        </form>
        {create.error && <ErrorAlert error={create.error} className="mt-3" />}
      </Card>
      <h2 className="mb-4 mt-10 text-lg font-semibold">Seus projetos de Clips</h2>
      {list.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-56" />
          ))}
        </div>
      ) : list.data?.items.length ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {list.data.items.map((p) => (
            <ProjectCard key={p.id} project={p} />
          ))}
        </div>
      ) : list.error ? (
        <ErrorAlert error={list.error} />
      ) : (
        <EmptyState icon={Clapperboard} title="Nenhum projeto de Clips" description="Crie um projeto acima e envie seu primeiro vídeo." />
      )}
    </div>
  );
}
