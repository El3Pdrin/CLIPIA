"use client";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Clapperboard, Plus } from "lucide-react";
import { Art } from "@/components/landing/art";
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
      <Card className="relative isolate overflow-hidden p-6 sm:p-10">
        <div aria-hidden className="absolute inset-y-0 right-0 -z-10 hidden w-1/2 lg:block"><Art variant="editor" /></div>
        <div aria-hidden className="absolute inset-0 -z-10 hidden bg-gradient-to-r from-card from-50% via-card/80 via-65% to-card/10 lg:block" />
        <h2 className="section-title">Novo projeto de cortes</h2>
        <p className="mb-6 mt-1.5 max-w-md text-sm text-fg-muted">Dê um nome ao projeto. Na próxima etapa você envia o vídeo ou importa por link.</p>
        <form onSubmit={onSubmit} noValidate className="flex max-w-xl flex-col gap-3 sm:flex-row sm:items-start">
          <div className="flex flex-1 flex-col gap-2">
            <Label htmlFor="title">Nome do projeto</Label>
            <Input id="title" placeholder="Ex.: Cortes da Live de GTA RP" {...register("title")} />
            <FieldError message={formState.errors.title?.message} />
          </div>
          <Button type="submit" loading={create.isPending} className="h-11 sm:mt-[22px]">
            <Plus /> Criar projeto
          </Button>
        </form>
        {create.error && <ErrorAlert error={create.error} className="mt-3" />}
      </Card>
      <h2 className="section-title mb-4 mt-12">Seus projetos de Clips</h2>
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
