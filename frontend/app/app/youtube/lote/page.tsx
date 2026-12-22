"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Film, Plus } from "lucide-react";
import { ErrorAlert, errorMessage } from "@/components/api-error";
import { BATCH_STATUS, BatchConfigFields, DEFAULT_BATCH_CONFIG } from "@/components/youtube/batch-config";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { useBatches, useCreateBatch, useIdeas } from "@/hooks/use-youtube";
import { formatDateTime } from "@/lib/format";
import type { BatchConfig } from "@/lib/types";

function parse(text: string) {
  return text.split("\n").map((l) => l.replace(/^\s*(?:\d+\s*[.)\-:]|[-*•])\s*/, "").trim()).filter((l) => l.length >= 3);
}

function NewBatch({ onCancel, max }: { onCancel: () => void; max: number }) {
  const router = useRouter();
  const create = useCreateBatch();
  const ideas = useIdeas();
  const [name, setName] = React.useState("");
  const [channel, setChannel] = React.useState("");
  const [cfg, setCfg] = React.useState<BatchConfig>(DEFAULT_BATCH_CONFIG);
  const [text, setText] = React.useState("");
  const [picked, setPicked] = React.useState<string[]>([]);
  const lines = parse(text);
  const saved = (ideas.data?.items ?? []).filter((i) => i.status !== "archived");
  const total = lines.length + picked.length;
  const onFile = async (f: File | undefined) => {
    if (!f) return;
    if (f.size > 200_000) return toast.error("Arquivo muito grande", "Use um .txt ou .csv com até 200 KB.");
    const content = await f.text();
    setText((t) => (t ? `${t}\n` : "") + content.split("\n").map((l) => l.split(/[;,\t]/)[0]).join("\n"));
  };
  const submit = () => create.mutate(
    { name, channel_id: channel || null, config: cfg, import_text: text, idea_ids: picked },
    { onSuccess: (b) => { toast.success("Lote criado. Revise o custo e inicie quando quiser."); router.push(`/app/youtube/lote/${b.id}`); },
      onError: (e) => toast.error("Não foi possível criar o lote", errorMessage(e)) },
  );
  return (
    <section className="space-y-5 rounded-2xl border border-line bg-card p-5">
      <h2 className="text-[19px] font-semibold tracking-tight">Novo lote</h2>
      <div className="space-y-1.5"><Label>Nome do lote</Label><Input value={name} maxLength={120} placeholder="Ex.: Curiosidades do Universo — semana 1" onChange={(e) => setName(e.target.value)} /></div>
      <BatchConfigFields value={cfg} onChange={setCfg} channelId={channel} onChannel={setChannel} />
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="space-y-1.5">
          <Label>Ideias (uma por linha)</Label>
          <Textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} placeholder={"1. Os mistérios de Saturno\n2. O que existe dentro de um buraco negro?\n3. A estrela mais perigosa do universo"} />
          <div className="flex items-center justify-between text-xs text-fg-muted">
            <label className="cursor-pointer underline">Importar lista (.txt/.csv)<input type="file" hidden accept=".txt,.csv,text/plain,text/csv" onChange={(e) => { void onFile(e.target.files?.[0]); e.target.value = ""; }} /></label>
            <span>{lines.length} ideia(s) reconhecida(s)</span>
          </div>
        </div>
        <div className="space-y-1.5">
          <Label>Ou adicione ideias salvas</Label>
          <div className="max-h-56 space-y-1 overflow-y-auto rounded-xl border border-line p-2">
            {saved.length ? saved.map((i) => (
              <label key={i.id} className="flex items-start gap-2 rounded-lg p-1.5 text-sm hover:bg-bg2">
                <input type="checkbox" className="mt-1 accent-[var(--color-brand)]" checked={picked.includes(i.id)}
                  onChange={(e) => setPicked(e.target.checked ? [...picked, i.id] : picked.filter((x) => x !== i.id))} />
                {i.title}
              </label>
            )) : <p className="p-2 text-xs text-fg-muted">Nenhuma ideia salva. Use o <Link href="/app/youtube/ideias" className="underline">Caçador de Ideias</Link>.</p>}
          </div>
        </div>
      </div>
      {total > max && <p className="text-sm text-amber-300">Um lote pode ter até {max} vídeos.</p>}
      <div className="flex flex-wrap items-center justify-end gap-2">
        <span className="mr-auto text-sm text-fg-muted">{total} vídeo(s) no lote. O custo total aparece antes de iniciar.</span>
        <Button variant="ghost" onClick={onCancel}>Cancelar</Button>
        <Button disabled={!name.trim() || total < 1 || total > max} loading={create.isPending} onClick={submit}>Criar lote</Button>
      </div>
    </section>
  );
}

export default function BatchesPage() {
  const q = useBatches();
  const [creating, setCreating] = React.useState(false);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="page-title">Produções em Lote</h1>
          <p className="mt-1 text-sm text-fg-muted">Produza vários vídeos de uma vez no modo automático. Cada vídeo é uma produção independente.</p>
        </div>
        {!creating && <Button onClick={() => setCreating(true)}><Plus className="size-4" />Novo lote</Button>}
      </div>
      {creating && <NewBatch onCancel={() => setCreating(false)} max={q.data?.max_items ?? 50} />}
      {q.error ? <ErrorAlert error={q.error} /> : !q.data ? <Skeleton className="h-40 rounded-2xl" /> : q.data.items.length === 0 ? (
        !creating && (
          <div className="rounded-2xl border border-dashed border-line p-10 text-center">
            <Film className="mx-auto size-8 text-fg-muted" />
            <p className="mt-3 font-medium">Nenhum lote ainda</p>
            <p className="mt-1 text-sm text-fg-muted">Crie um lote com uma lista de ideias para produzir vários vídeos de uma vez.</p>
            <Button className="mt-4" onClick={() => setCreating(true)}><Plus className="size-4" />Criar primeiro lote</Button>
          </div>
        )
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {q.data.items.map((b) => {
            const [label, variant] = BATCH_STATUS[b.status];
            return (
              <Link key={b.id} href={`/app/youtube/lote/${b.id}`} className="rounded-2xl border border-line bg-card p-4 transition-colors hover:border-[#3a3a3a]">
                <div className="flex items-start justify-between gap-2"><p className="font-semibold">{b.name}</p><Badge variant={variant}>{label}</Badge></div>
                <p className="mt-1 text-xs text-fg-muted">{b.total} vídeo(s) · {b.counts.completed} concluído(s){b.counts.failed ? ` · ${b.counts.failed} com falha` : ""}{b.labels.channel ? ` · ${b.labels.channel}` : ""}</p>
                <div className="mt-3 h-1.5 rounded-full bg-bg"><div className="h-1.5 rounded-full bg-brand" style={{ width: `${b.overall_progress}%` }} /></div>
                <p className="mt-2 text-xs text-fg-muted">Criado em {formatDateTime(b.created_at)}</p>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
