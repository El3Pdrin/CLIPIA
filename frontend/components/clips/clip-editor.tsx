"use client";
import * as React from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Coins, Film, Save } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { FieldError, Label } from "@/components/ui/label";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { useClipDryRun, useClipRender, useClipUpdate } from "@/hooks/use-projects";
import { newIdempotencyKey } from "@/lib/api";
import { formatCredits, formatSeconds } from "@/lib/format";
import type { ClipUpdateIn, EditQuote, Scene } from "@/lib/types";

const schema = z
  .object({
    title: z.string().max(200, "Máximo 200 caracteres"),
    caption: z.string().max(5000, "Máximo 5000 caracteres"),
    start_seconds: z.number({ message: "Informe o início" }).min(0, "Não pode ser negativo"),
    end_seconds: z.number({ message: "Informe o fim" }).min(0, "Não pode ser negativo"),
    reframe_x: z.number().min(0).max(1),
  })
  .refine((v) => v.end_seconds > v.start_seconds, { message: "O fim deve ser maior que o início", path: ["end_seconds"] });
type Values = z.infer<typeof schema>;

function diff(scene: Scene, v: Values): ClipUpdateIn {
  const out: ClipUpdateIn = {};
  if ((scene.title ?? "") !== v.title) out.title = v.title;
  if ((scene.caption ?? "") !== v.caption) out.caption = v.caption;
  if ((scene.start_seconds ?? 0) !== v.start_seconds) out.start_seconds = v.start_seconds;
  if ((scene.end_seconds ?? 0) !== v.end_seconds) out.end_seconds = v.end_seconds;
  if (scene.reframe_x !== v.reframe_x) out.reframe_x = v.reframe_x;
  return out;
}

export function ClipEditor({ projectId, scene, onRenderStarted }: { projectId: string; scene: Scene; onRenderStarted?: (jobId: string) => void }) {
  const dry = useClipDryRun();
  const update = useClipUpdate(projectId);
  const render = useClipRender(projectId);
  const [quote, setQuote] = React.useState<{ body: ClipUpdateIn; result: EditQuote } | null>(null);
  const defaults: Values = {
    title: scene.title ?? "",
    caption: scene.caption ?? "",
    start_seconds: scene.start_seconds ?? 0,
    end_seconds: scene.end_seconds ?? 0,
    reframe_x: scene.reframe_x ?? 0.5,
  };
  const { register, handleSubmit, formState, watch } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: defaults });

  const values = watch();
  React.useEffect(() => {
    // qualquer alteração invalida o orçamento anterior
    setQuote(null);
  }, [values.title, values.caption, values.start_seconds, values.end_seconds, values.reframe_x]);

  const e = formState.errors;
  const calc = handleSubmit(async (v) => {
    const body = diff(scene, v);
    if (!Object.keys(body).length) {
      toast.info("Nenhuma alteração para salvar.");
      return;
    }
    try {
      const result = await dry.mutateAsync({ sceneId: scene.id, body });
      setQuote({ body, result });
    } catch {
      /* ErrorAlert */
    }
  });

  const save = async (andRender: boolean) => {
    if (!quote) return;
    try {
      await update.mutateAsync({ sceneId: scene.id, body: quote.body });
      toast.success("Clip salvo.");
      setQuote(null);
      if (andRender) {
        const job = await render.mutateAsync({ sceneId: scene.id, idempotencyKey: newIdempotencyKey() });
        toast.info("Renderização iniciada.");
        onRenderStarted?.(job.id);
      }
    } catch {
      /* ErrorAlert */
    }
  };

  const doRender = async () => {
    try {
      const job = await render.mutateAsync({ sceneId: scene.id, idempotencyKey: newIdempotencyKey() });
      toast.info("Renderização iniciada.");
      onRenderStarted?.(job.id);
    } catch {
      /* ErrorAlert */
    }
  };

  return (
    <Card className="p-5">
      <form onSubmit={calc} noValidate className="flex flex-col gap-4">
        <div className="flex flex-col gap-2">
          <Label htmlFor="clip-title">Título</Label>
          <Input id="clip-title" {...register("title")} />
          <FieldError message={e.title?.message} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="clip-caption">Texto da legenda</Label>
          <Textarea id="clip-caption" rows={4} {...register("caption")} />
          <FieldError message={e.caption?.message} />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div className="flex flex-col gap-2">
            <Label htmlFor="clip-start">Início (s)</Label>
            <Input id="clip-start" type="number" step="0.1" min={0} {...register("start_seconds", { valueAsNumber: true })} />
            <FieldError message={e.start_seconds?.message} />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="clip-end">Fim (s)</Label>
            <Input id="clip-end" type="number" step="0.1" min={0} {...register("end_seconds", { valueAsNumber: true })} />
            <FieldError message={e.end_seconds?.message} />
          </div>
        </div>
        <p className="-mt-2 text-xs text-fg-muted">
          Duração: {formatSeconds(Math.max(0, (values.end_seconds || 0) - (values.start_seconds || 0)))}
        </p>
        <div className="flex flex-col gap-2">
          <Label htmlFor="clip-reframe">Enquadramento horizontal ({Math.round((values.reframe_x ?? 0.5) * 100)}%)</Label>
          <input id="clip-reframe" type="range" min={0} max={1} step={0.01} className="accent-[#7C3AED]" {...register("reframe_x", { valueAsNumber: true })} />
          <div className="flex justify-between text-[11px] text-fg-muted">
            <span>Esquerda</span>
            <span>Centro</span>
            <span>Direita</span>
          </div>
        </div>
        {(dry.error || update.error || render.error) && <ErrorAlert error={dry.error || update.error || render.error} />}
        {quote ? (
          <div className="rounded-xl border border-brand/40 bg-brand/10 p-4">
            <p className="flex items-center gap-2 font-semibold" data-testid="dry-run-cost">
              <Coins className="size-4 text-brand-light" /> Custo: {formatCredits(quote.result.credits)}
            </p>
            {quote.result.reason && <p className="mt-1 text-xs text-fg-muted">{quote.result.reason}</p>}
            {quote.result.reprocess?.length > 0 && <p className="mt-1 text-xs text-fg-muted">Reprocessa: {quote.result.reprocess.join(", ")}</p>}
            <div className="mt-3 flex flex-wrap gap-2">
              <Button type="button" onClick={() => save(false)} loading={update.isPending && !render.isPending}>
                <Save /> Salvar
              </Button>
              <Button type="button" variant="secondary" onClick={() => save(true)} loading={render.isPending}>
                <Film /> Salvar e renderizar
              </Button>
              <Button type="button" variant="ghost" onClick={() => setQuote(null)}>
                Cancelar
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap gap-2">
            <Button type="submit" loading={dry.isPending}>
              <Coins /> Calcular custo e salvar
            </Button>
            {scene.dirty?.length > 0 && (
              <Button type="button" variant="secondary" onClick={doRender} loading={render.isPending}>
                <Film /> Renderizar
              </Button>
            )}
          </div>
        )}
      </form>
    </Card>
  );
}
