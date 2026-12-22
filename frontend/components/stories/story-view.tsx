"use client";
import * as React from "react";
import { Coins, FileText, Film, Sparkles, Wand2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorAlert } from "@/components/api-error";
import { EmptyState } from "@/components/empty-state";
import { AssetPreview } from "@/components/asset-preview";
import { JobProgressView, JobTracker } from "@/components/job-progress";
import { ScriptEditor } from "./script-editor";
import { EditsPanel } from "./edits-panel";
import { useStoryGenerate, useStoryQuote, useStoryScript } from "@/hooks/use-projects";
import { usePricing } from "@/hooks/use-credits";
import { newIdempotencyKey } from "@/lib/api";
import { isActiveJob } from "@/lib/constants";
import { formatCredits } from "@/lib/format";
import type { ProjectDetail, Quote, StoryScript, StoryScriptIn } from "@/lib/types";

function scriptFromProject(p: ProjectDetail): StoryScript | null {
  if (p.script?.scenes?.length) return p.script;
  const scenes = p.scenes.filter((s) => s.kind === "story_scene");
  if (!scenes.length) return null;
  return {
    title: p.title,
    logline: "",
    scenes: scenes.map((s) => ({
      index: s.index,
      title: s.title ?? "",
      narration: s.narration ?? "",
      visual_prompt: s.visual_prompt ?? "",
      duration_seconds: s.duration_seconds ?? 5,
      character_names: [],
    })),
  };
}

function GenerateBox({ projectId, onStarted, unsaved }: { projectId: string; onStarted: (id: string) => void; unsaved?: boolean }) {
  const quote = useStoryQuote(projectId);
  const gen = useStoryGenerate(projectId);
  const [pending, setPending] = React.useState<{ q: Quote; key: string } | null>(null);
  const ask = async () => {
    try {
      const q = await quote.mutateAsync();
      setPending({ q, key: newIdempotencyKey() });
    } catch {
      /* ErrorAlert */
    }
  };
  const confirm = async () => {
    if (!pending) return;
    try {
      const job = await gen.mutateAsync(pending.key);
      setPending(null);
      onStarted(job.id);
    } catch {
      /* ErrorAlert */
    }
  };
  return (
    <Card className="flex flex-col gap-3 p-5">
      <h3 className="flex items-center gap-2 font-semibold">
        <Film className="size-4 text-brand-light" /> Gerar vídeo
      </h3>
      <p className="text-sm text-fg-muted">
        Salve o roteiro antes de gerar. Imagens e narração são criadas para cada cena; a animação com IA, só nas cenas marcadas.
      </p>
      {unsaved && (
        <p className="text-sm text-amber-300" role="status">
          Há alterações não salvas no roteiro (incluindo as cenas marcadas para animar). Salve para atualizar o orçamento.
        </p>
      )}
      {quote.error && <ErrorAlert error={quote.error} />}
      <Button onClick={ask} loading={quote.isPending} disabled={unsaved}>
        <Coins /> Ver orçamento e gerar
      </Button>
      <ConfirmDialog
        open={!!pending}
        onOpenChange={(v) => !v && setPending(null)}
        title="Confirmar geração"
        description="Os créditos ficam reservados durante a geração. Falhas técnicas são reembolsadas automaticamente."
        confirmLabel="Gerar agora"
        loading={gen.isPending}
        onConfirm={confirm}
      >
        {pending && (
          <div className="space-y-2 rounded-xl border border-line bg-card p-4 text-sm">
            <div className="flex justify-between">
              <span className="text-fg-muted">Custo</span>
              <span className="font-semibold">{formatCredits(pending.q.credits)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-fg-muted">Seu saldo</span>
              <span>{formatCredits(pending.q.balance)}</span>
            </div>
            {!pending.q.sufficient && <p className="text-amber-300">Saldo insuficiente — compre créditos para continuar.</p>}
          </div>
        )}
        {gen.error && <ErrorAlert error={gen.error} className="mt-3" />}
      </ConfirmDialog>
    </Card>
  );
}

function RetryScript({ project }: { project: ProjectDetail }) {
  const script = useStoryScript(project.id);
  const s = project.settings as Partial<StoryScriptIn>;
  const canRetry = typeof s.prompt === "string" && s.prompt.length >= 10;
  return (
    <EmptyState
      icon={FileText}
      title="Roteiro ainda não disponível"
      description={canRetry ? "A geração do roteiro não foi concluída. Você pode tentar novamente." : "Crie uma nova story a partir do assistente."}
      action={
        canRetry ? (
          <div className="flex flex-col items-center gap-2">
            <Button
              loading={script.isPending}
              onClick={() =>
                script.mutate({
                  prompt: s.prompt!,
                  duration_seconds: (s.duration_seconds as StoryScriptIn["duration_seconds"]) ?? 60,
                  style: s.style ?? "cinematográfico",
                  aspect: s.aspect ?? "9:16",
                  language: s.language ?? "pt-BR",
                  character_ids: s.character_ids ?? [],
                })
              }
            >
              <Sparkles /> Gerar roteiro novamente
            </Button>
            {script.error && <ErrorAlert error={script.error} />}
          </div>
        ) : null
      }
    />
  );
}

export function StoryView({ project }: { project: ProjectDetail }) {
  const [trackJob, setTrackJob] = React.useState<string | null>(null);
  const [scriptDirty, setScriptDirty] = React.useState(false);
  const scriptLimit = usePricing().data?.free_script_generations_per_project;
  const jobs = [...project.jobs].sort((a, b) => b.created_at.localeCompare(a.created_at));
  const activeJob = jobs.find((j) => isActiveJob(j.status));
  const lastFailed = jobs[0]?.status === "failed" ? jobs[0] : null;
  const script = scriptFromProject(project);
  const outputJob = jobs.find((j) => j.status === "succeeded" && j.output_asset_id && (j.type.includes("generate") || j.type.includes("edit")));
  const outputAssetId =
    outputJob?.output_asset_id ?? [...project.assets].reverse().find((a) => a.kind === "render" && !a.scene_id)?.id ?? null;
  const outputAsset = project.assets.find((a) => a.id === outputAssetId) ?? null;
  const storyScenes = project.scenes.filter((s) => s.kind === "story_scene").sort((a, b) => a.index - b.index);
  const busy = !!activeJob || !!trackJob;

  return (
    <div className="flex flex-col gap-6">
      {trackJob && <JobTracker jobId={trackJob} onDone={() => setTrackJob(null)} />}
      {!trackJob && activeJob && <JobTracker jobId={activeJob.id} />}
      {!busy && lastFailed && <JobProgressView job={lastFailed} />}

      {!script && !busy && <RetryScript project={project} />}

      {script && (
        <Tabs defaultValue={outputAssetId ? "resultado" : "roteiro"}>
          <TabsList>
            <TabsTrigger value="roteiro">
              <FileText className="size-4" /> Roteiro
            </TabsTrigger>
            <TabsTrigger value="resultado">
              <Film className="size-4" /> Resultado
            </TabsTrigger>
            <TabsTrigger value="edicoes" disabled={!outputAssetId}>
              <Wand2 className="size-4" /> Edições
            </TabsTrigger>
          </TabsList>
          <TabsContent value="roteiro">
            <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
              <ScriptEditor key={project.updated_at} projectId={project.id} script={script} readOnly={busy} onDirtyChange={setScriptDirty} />
              <div className="flex flex-col gap-4 lg:sticky lg:top-20 lg:self-start">
                {!busy && <GenerateBox projectId={project.id} onStarted={setTrackJob} unsaved={scriptDirty} />}
                <Card className="p-5 text-xs text-fg-muted">
                  Gerações de roteiro usadas: {project.script_generations}{scriptLimit != null ? ` de ${scriptLimit}` : ""}. Qualquer custo é exibido antes de confirmar.
                </Card>
              </div>
            </div>
          </TabsContent>
          <TabsContent value="resultado">
            {outputAssetId ? (
              <div className="mx-auto max-w-4xl">
                <AssetPreview assetId={outputAssetId} asset={outputAsset} title={project.title} />
              </div>
            ) : (
              <EmptyState icon={Film} title="Nenhum vídeo gerado ainda" description="Revise o roteiro e clique em gerar para criar o vídeo." />
            )}
          </TabsContent>
          <TabsContent value="edicoes">
            <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
              {outputAssetId && <AssetPreview assetId={outputAssetId} asset={outputAsset} title={project.title} />}
              <EditsPanel projectId={project.id} scenes={storyScenes} onJobStarted={setTrackJob} />
            </div>
          </TabsContent>
        </Tabs>
      )}
    </div>
  );
}
