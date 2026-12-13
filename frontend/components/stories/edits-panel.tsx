"use client";
import * as React from "react";
import { Coins, Wand2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { NativeSelect } from "@/components/ui/select";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { usePricing } from "@/hooks/use-credits";
import { useStoryEdit, useStoryEditQuote } from "@/hooks/use-projects";
import { newIdempotencyKey } from "@/lib/api";
import { formatCredits } from "@/lib/format";
import type { EditQuote, Scene, StoryEditType } from "@/lib/types";

const EDIT_TYPES: { value: StoryEditType; label: string; needsScene: boolean; field?: string; fieldLabel?: string }[] = [
  { value: "text", label: "Texto da narração", needsScene: true, field: "narration", fieldLabel: "Nova narração" },
  { value: "caption", label: "Legenda", needsScene: true, field: "caption", fieldLabel: "Nova legenda" },
  { value: "music", label: "Música de fundo", needsScene: false, field: "music", fieldLabel: "Estilo da música (ex.: épica, calma, lo-fi)" },
  { value: "scene_image", label: "Trocar imagem da cena", needsScene: true, field: "visual_prompt", fieldLabel: "Novo prompt visual" },
  { value: "full", label: "Regenerar história completa", needsScene: false },
];

export function EditsPanel({ projectId, scenes, onJobStarted }: { projectId: string; scenes: Scene[]; onJobStarted?: (jobId: string) => void }) {
  const [type, setType] = React.useState<StoryEditType>("text");
  const [sceneId, setSceneId] = React.useState<string>(scenes[0]?.id ?? "");
  const [value, setValue] = React.useState("");
  // O orçamento vale só para a combinação de campos que o gerou; qualquer alteração o invalida.
  const inputKey = `${type}|${sceneId}|${value}`;
  const [quoted, setQuoted] = React.useState<{ key: string; quote: EditQuote } | null>(null);
  const quote = quoted?.key === inputKey ? quoted.quote : null;
  const setQuote = (q: EditQuote | null) => setQuoted(q ? { key: inputKey, quote: q } : null);
  const quoteM = useStoryEditQuote(projectId);
  const edit = useStoryEdit(projectId);
  const prices = usePricing().data?.edits;
  // Preços vêm do backend; -1 = custo integral da história.
  const hint = (t: StoryEditType) => {
    const n = prices?.[t];
    if (t === "full") return " — Custo integral";
    return n === undefined ? "" : ` — ${n === 0 ? "Grátis" : formatCredits(n)}`;
  };
  const def = EDIT_TYPES.find((t) => t.value === type)!;

  const body = () => ({
    edit_type: type,
    scene_id: def.needsScene ? sceneId || null : null,
    payload: def.field ? { [def.field]: value } : {},
  });

  const getQuote = async () => {
    try {
      setQuote(await quoteM.mutateAsync(body()));
    } catch {
      /* ErrorAlert */
    }
  };
  const apply = async () => {
    try {
      const job = await edit.mutateAsync({ body: body(), idempotencyKey: newIdempotencyKey() });
      toast.success("Edição enviada para processamento.");
      setQuote(null);
      setValue("");
      onJobStarted?.(job.id);
    } catch {
      /* ErrorAlert */
    }
  };
  const canQuote = (!def.needsScene || !!sceneId) && (!def.field || value.trim().length > 0);

  return (
    <Card className="flex flex-col gap-4 p-5">
      <div>
        <h3 className="flex items-center gap-2 font-semibold">
          <Wand2 className="size-4 text-brand-light" /> Edições
        </h3>
        <p className="mt-1 text-xs text-fg-muted">O custo é calculado antes de aplicar.</p>
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="edit-type">Tipo de edição</Label>
        <NativeSelect id="edit-type" value={type} onChange={(e) => setType(e.target.value as StoryEditType)}>
          {EDIT_TYPES.map((t) => (
            <option key={t.value} value={t.value}>
              {t.label}
              {hint(t.value)}
            </option>
          ))}
        </NativeSelect>
      </div>
      {def.needsScene && (
        <div className="flex flex-col gap-2">
          <Label htmlFor="edit-scene">Cena</Label>
          <NativeSelect id="edit-scene" value={sceneId} onChange={(e) => setSceneId(e.target.value)}>
            {scenes.map((s, i) => (
              <option key={s.id} value={s.id}>
                Cena {i + 1}
                {s.title ? ` · ${s.title}` : ""}
              </option>
            ))}
          </NativeSelect>
        </div>
      )}
      {def.field && (
        <div className="flex flex-col gap-2">
          <Label htmlFor="edit-value">{def.fieldLabel}</Label>
          <Textarea id="edit-value" rows={3} value={value} onChange={(e) => setValue(e.target.value)} />
        </div>
      )}
      {(quoteM.error || edit.error) && <ErrorAlert error={quoteM.error || edit.error} />}
      {quote ? (
        <div className="rounded-xl border border-brand/40 bg-brand/10 p-4">
          <p className="flex items-center gap-2 font-semibold">
            <Coins className="size-4 text-brand-light" /> Custo: {formatCredits(quote.credits)}
          </p>
          {quote.reason && <p className="mt-1 text-xs text-fg-muted">{quote.reason}</p>}
          <div className="mt-3 flex gap-2">
            <Button onClick={apply} loading={edit.isPending}>
              Aplicar edição
            </Button>
            <Button variant="ghost" onClick={() => setQuote(null)}>
              Cancelar
            </Button>
          </div>
        </div>
      ) : (
        <Button variant="secondary" onClick={getQuote} disabled={!canQuote} loading={quoteM.isPending}>
          <Coins /> Ver custo
        </Button>
      )}
    </Card>
  );
}
