"use client";
import * as React from "react";
import { useFieldArray, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ArrowDown, ArrowUp, Plus, Save, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { FieldError, Label } from "@/components/ui/label";
import { SwitchField } from "@/components/ui/switch";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { useSaveScript } from "@/hooks/use-projects";
import { usePricing } from "@/hooks/use-credits";
import type { StoryScript } from "@/lib/types";

const sceneSchema = z.object({
  title: z.string().trim().min(1, "Informe o título").max(120),
  narration: z.string().trim().min(1, "Informe a narração").max(1200),
  visual_prompt: z.string().trim().min(1, "Descreva o visual").max(1500),
  duration_seconds: z.number({ message: "Informe a duração" }).min(2, "Mínimo 2s").max(60, "Máximo 60s"),
  character_names: z.array(z.string()),
  animate: z.boolean(),
});

/** Segundos animados cobrados por cena: inteiro de 2 a 10 (o vídeo congela o último quadro se a cena for maior). */
export function animatedSeconds(duration: number): number {
  return Math.max(2, Math.min(10, Math.ceil(Number(duration) || 5)));
}

const schema = z.object({
  title: z.string().trim().min(1, "Informe o título").max(160),
  logline: z.string().max(500),
  scenes: z.array(sceneSchema).min(1, "O roteiro precisa de pelo menos 1 cena").max(40, "Máximo de 40 cenas"),
});
type Values = z.infer<typeof schema>;

export function toPayload(v: Values): StoryScript {
  return {
    title: v.title.trim(),
    logline: v.logline.trim(),
    scenes: v.scenes.map((s, i) => ({
      index: i,
      title: s.title.trim(),
      narration: s.narration.trim(),
      visual_prompt: s.visual_prompt.trim(),
      duration_seconds: s.duration_seconds,
      character_names: s.character_names ?? [],
      animate: s.animate,
    })),
  };
}

export function ScriptEditor({
  projectId,
  script,
  readOnly,
  onDirtyChange,
}: {
  projectId: string;
  script: StoryScript;
  readOnly?: boolean;
  onDirtyChange?: (dirty: boolean) => void;
}) {
  const save = useSaveScript(projectId);
  const perSecond = usePricing().data?.animation_per_second;
  const { register, handleSubmit, control, formState, watch, setValue } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      title: script.title ?? "",
      logline: script.logline ?? "",
      scenes: [...(script.scenes ?? [])]
        .sort((a, b) => a.index - b.index)
        .map((s) => ({
          title: s.title ?? "",
          narration: s.narration ?? "",
          visual_prompt: s.visual_prompt ?? "",
          duration_seconds: s.duration_seconds ?? 5,
          character_names: s.character_names ?? [],
          animate: s.animate ?? false,
        })),
    },
  });
  const { fields, append, remove, move } = useFieldArray({ control, name: "scenes" });
  const scenes = watch("scenes");
  const total = scenes.reduce((acc, s) => acc + (Number(s.duration_seconds) || 0), 0);
  const animSecs = scenes.reduce((acc, s) => acc + (s.animate ? animatedSeconds(s.duration_seconds) : 0), 0);
  const e = formState.errors;
  const dirty = formState.isDirty;
  React.useEffect(() => {
    onDirtyChange?.(dirty);
    return () => onDirtyChange?.(false);
  }, [dirty, onDirtyChange]);

  const onSubmit = handleSubmit(async (v) => {
    try {
      await save.mutateAsync(toPayload(v));
      toast.success("Roteiro salvo.");
    } catch {
      /* ErrorAlert */
    }
  });

  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
      <Card className="grid gap-4 p-5">
        <div className="flex flex-col gap-2">
          <Label htmlFor="script-title">Título</Label>
          <Input id="script-title" disabled={readOnly} {...register("title")} />
          <FieldError message={e.title?.message} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="script-logline">Logline</Label>
          <Textarea id="script-logline" rows={2} disabled={readOnly} {...register("logline")} />
          <FieldError message={e.logline?.message} />
        </div>
        <p className="text-xs text-fg-muted">
          {fields.length} {fields.length === 1 ? "cena" : "cenas"} · duração estimada {Math.round(total)}s
          {animSecs > 0 && ` · ${animSecs}s animados com IA${perSecond ? ` (+${animSecs * perSecond} créditos)` : ""}`}
        </p>
        <p className="text-xs text-fg-muted">
          &quot;Animar com IA&quot; é cobrado por segundo animado (até 10 s por cena; depois disso o último quadro fica parado).
          Em uma história já gerada, a mudança vale na próxima edição ou geração, com o custo mostrado no orçamento.
        </p>
      </Card>

      {fields.map((f, i) => (
        <Card key={f.id} className="p-5" data-testid="scene-card">
          <div className="mb-3 flex items-center justify-between gap-2">
            <span className="text-sm font-semibold text-brand-light">Cena {i + 1}</span>
            {!readOnly && (
              <div className="flex gap-1">
                <Button type="button" variant="ghost" size="icon" className="size-8" disabled={i === 0} onClick={() => move(i, i - 1)} aria-label={`Mover cena ${i + 1} para cima`}>
                  <ArrowUp />
                </Button>
                <Button type="button" variant="ghost" size="icon" className="size-8" disabled={i === fields.length - 1} onClick={() => move(i, i + 1)} aria-label={`Mover cena ${i + 1} para baixo`}>
                  <ArrowDown />
                </Button>
                <Button type="button" variant="ghost" size="icon" className="size-8" disabled={fields.length <= 1} onClick={() => remove(i)} aria-label={`Remover cena ${i + 1}`}>
                  <Trash2 />
                </Button>
              </div>
            )}
          </div>
          <div className="grid gap-3 md:grid-cols-[1fr_140px]">
            <div className="flex flex-col gap-2">
              <Label htmlFor={`scene-${i}-title`}>Título da cena</Label>
              <Input id={`scene-${i}-title`} disabled={readOnly} {...register(`scenes.${i}.title`)} />
              <FieldError message={e.scenes?.[i]?.title?.message} />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor={`scene-${i}-duration`}>Duração (s)</Label>
              <Input id={`scene-${i}-duration`} type="number" step="0.5" disabled={readOnly} {...register(`scenes.${i}.duration_seconds`, { valueAsNumber: true })} />
              <FieldError message={e.scenes?.[i]?.duration_seconds?.message} />
            </div>
          </div>
          <div className="mt-3 flex flex-col gap-2">
            <Label htmlFor={`scene-${i}-narration`}>Narração</Label>
            <Textarea id={`scene-${i}-narration`} rows={3} disabled={readOnly} {...register(`scenes.${i}.narration`)} />
            <FieldError message={e.scenes?.[i]?.narration?.message} />
          </div>
          <div className="mt-3 flex flex-col gap-2">
            <Label htmlFor={`scene-${i}-visual`}>Prompt visual</Label>
            <Textarea id={`scene-${i}-visual`} rows={2} disabled={readOnly} {...register(`scenes.${i}.visual_prompt`)} />
            <FieldError message={e.scenes?.[i]?.visual_prompt?.message} />
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <SwitchField
              checked={!!scenes[i]?.animate}
              disabled={readOnly}
              onCheckedChange={(v) => setValue(`scenes.${i}.animate`, v, { shouldDirty: true })}
              label="Animar com IA"
            />
            <span className="text-xs text-fg-muted">
              {scenes[i]?.animate
                ? `${animatedSeconds(scenes[i].duration_seconds)}s animados` +
                  (perSecond ? ` · +${animatedSeconds(scenes[i].duration_seconds) * perSecond} créditos` : "")
                : "Sem animação: movimento suave de câmera sobre a imagem"}
            </span>
          </div>
        </Card>
      ))}
      <FieldError message={e.scenes?.message ?? e.scenes?.root?.message} />

      {!readOnly && (
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="secondary"
            disabled={fields.length >= 40}
            onClick={() => append({ title: `Cena ${fields.length + 1}`, narration: "", visual_prompt: "", duration_seconds: 5, character_names: [], animate: false })}
          >
            <Plus /> Adicionar cena
          </Button>
          <Button type="submit" loading={save.isPending}>
            <Save /> Salvar roteiro (grátis)
          </Button>
        </div>
      )}
      {save.error && <ErrorAlert error={save.error} />}
    </form>
  );
}
