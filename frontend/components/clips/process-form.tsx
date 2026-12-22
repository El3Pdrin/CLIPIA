"use client";
import Link from "next/link";
import * as React from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Coins } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { FieldError, Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/select";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorAlert } from "@/components/api-error";
import { useClipsProcess, useClipsQuote } from "@/hooks/use-projects";
import { newIdempotencyKey } from "@/lib/api";
import { formatCredits } from "@/lib/format";
import type { ClipsProcessIn, Quote } from "@/lib/types";

const schema = z
  .object({
    clip_count: z.number({ message: "Informe um número" }).int().min(1, "Mínimo 1").max(20, "Máximo 20"),
    aspect: z.enum(["9:16", "1:1", "16:9"]),
    captions: z.boolean(),
    caption_style: z.enum(["bold", "minimal", "karaoke"]),
    min_seconds: z.number({ message: "Informe um número" }).int().min(5, "Mínimo 5s").max(120, "Máximo 120s"),
    max_seconds: z.number({ message: "Informe um número" }).int().min(10, "Mínimo 10s").max(180, "Máximo 180s"),
    language: z.string().min(2).max(10),
  })
  .refine((v) => v.max_seconds > v.min_seconds, { message: "A duração máxima deve ser maior que a mínima", path: ["max_seconds"] });

export function ClipsProcessForm({ projectId, onStarted }: { projectId: string; onStarted?: (jobId: string) => void }) {
  const quote = useClipsQuote(projectId);
  const process = useClipsProcess(projectId);
  const [pending, setPending] = React.useState<{ body: ClipsProcessIn; quote: Quote; key: string } | null>(null);
  const { register, handleSubmit, formState, watch } = useForm<ClipsProcessIn>({
    resolver: zodResolver(schema),
    defaultValues: { clip_count: 5, aspect: "9:16", captions: true, caption_style: "bold", min_seconds: 15, max_seconds: 60, language: "pt-BR" },
  });
  const e = formState.errors;
  const onSubmit = handleSubmit(async (body) => {
    try {
      const q = await quote.mutateAsync(body);
      setPending({ body, quote: q, key: newIdempotencyKey() });
    } catch {
      /* ErrorAlert */
    }
  });
  const confirm = async () => {
    if (!pending) return;
    try {
      const job = await process.mutateAsync({ body: pending.body, idempotencyKey: pending.key });
      setPending(null);
      onStarted?.(job.id);
    } catch {
      /* ErrorAlert */
    }
  };
  return (
    <Card className="p-5 sm:p-8">
      <h2 className="section-title">2. Opções dos clips</h2>
      <form onSubmit={onSubmit} noValidate className="mt-6 grid gap-x-4 gap-y-5 sm:grid-cols-2 lg:grid-cols-3">
        <div className="flex flex-col gap-2">
          <Label htmlFor="clip_count">Quantidade de clips</Label>
          <Input id="clip_count" type="number" min={1} max={20} {...register("clip_count", { valueAsNumber: true })} />
          <FieldError message={e.clip_count?.message} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="aspect">Formato</Label>
          <NativeSelect id="aspect" {...register("aspect")}>
            <option value="9:16">Vertical 9:16 (Reels, TikTok, Shorts)</option>
            <option value="1:1">Quadrado 1:1</option>
            <option value="16:9">Horizontal 16:9</option>
          </NativeSelect>
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="min_seconds">Duração mínima (s)</Label>
          <Input id="min_seconds" type="number" {...register("min_seconds", { valueAsNumber: true })} />
          <FieldError message={e.min_seconds?.message} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="max_seconds">Duração máxima (s)</Label>
          <Input id="max_seconds" type="number" {...register("max_seconds", { valueAsNumber: true })} />
          <FieldError message={e.max_seconds?.message} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="caption_style">Estilo de legenda</Label>
          <NativeSelect id="caption_style" disabled={!watch("captions")} {...register("caption_style")}>
            <option value="bold">Bold</option>
            <option value="minimal">Minimal</option>
            <option value="karaoke">Karaokê</option>
          </NativeSelect>
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="language">Idioma do vídeo</Label>
          <NativeSelect id="language" {...register("language")}>
            <option value="pt-BR">Português (Brasil)</option>
            <option value="en">Inglês</option>
            <option value="es">Espanhol</option>
          </NativeSelect>
        </div>
        <label className="flex items-center gap-2 text-sm sm:col-span-full">
          <input type="checkbox" className="size-4 accent-brand" {...register("captions")} /> Gerar legendas automáticas
        </label>
        {quote.error && <ErrorAlert error={quote.error} className="sm:col-span-full" />}
        <div className="sm:col-span-full">
          <Button type="submit" size="lg" loading={quote.isPending}>
            <Coins /> Ver orçamento
          </Button>
        </div>
      </form>
      <ConfirmDialog
        open={!!pending}
        onOpenChange={(v) => !v && setPending(null)}
        title="Confirmar processamento"
        description="Os créditos ficam reservados e são confirmados ao final. Em caso de falha técnica, são devolvidos."
        confirmLabel="Confirmar e processar"
        loading={process.isPending}
        onConfirm={confirm}
      >
        {pending && (
          <div className="space-y-2 rounded-xl border border-line bg-card p-4 text-sm">
            <div className="flex justify-between">
              <span className="text-fg-muted">Custo</span>
              <span className="font-semibold">{formatCredits(pending.quote.credits)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-fg-muted">Seu saldo</span>
              <span>{formatCredits(pending.quote.balance)}</span>
            </div>
          </div>
        )}
        {pending && !pending.quote.sufficient && (
          <p className="mt-3 text-sm text-amber-300">
            Saldo insuficiente.{" "}
            <Link href="/app/creditos" className="underline">
              Comprar créditos
            </Link>
          </p>
        )}
        {process.error && <ErrorAlert error={process.error} className="mt-3" />}
      </ConfirmDialog>
    </Card>
  );
}
