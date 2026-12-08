"use client";
import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { AlertTriangle, ArrowDown, ArrowLeft, ArrowUp, Ban, ExternalLink, Pause, Play, Plus, RefreshCw, Save, Trash2 } from "lucide-react";
import { ErrorAlert, errorMessage } from "@/components/api-error";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { BATCH_STATUS, BatchConfigFields } from "@/components/youtube/batch-config";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { useBatch, useBatchAction } from "@/hooks/use-youtube";
import { formatCredits, formatDateTime } from "@/lib/format";
import type { Batch, BatchConfig, BatchItem, BatchItemStatus } from "@/lib/types";

const ITEM_STATUS: Record<BatchItemStatus, [string, "secondary" | "info" | "warning" | "success" | "destructive"]> = {
  pending: ["Na fila", "secondary"], running: ["Produzindo", "info"], completed: ["Concluído", "success"], failed: ["Falha", "destructive"],
  cancelled: ["Cancelado", "secondary"], insufficient_balance: ["Sem saldo", "warning"],
};

function StartDialog({ b, open, onOpenChange }: { b: Batch; open: boolean; onOpenChange: (v: boolean) => void }) {
  const act = useBatchAction(b.id);
  const q = b.quote!;
  const [strategy, setStrategy] = React.useState<"all" | "partial">(q.sufficient ? "all" : "partial");
  const go = () => act.mutate({ path: "/start", body: { strategy } }, {
    onSuccess: () => { toast.success("Lote iniciado."); onOpenChange(false); },
    onError: (e) => toast.error("Não foi possível iniciar", errorMessage(e)),
  });
  return (
    <ConfirmDialog open={open} onOpenChange={onOpenChange} title={b.status === "paused" ? "Retomar lote" : "Iniciar lote"} confirmLabel={b.status === "paused" ? "Retomar" : "Iniciar"}
      loading={act.isPending} onConfirm={go}>
      <div className="space-y-3 text-sm">
        <ul className="space-y-1 rounded-xl border border-line p-3">
          {q.breakdown.map((i) => <li key={i.item} className="flex justify-between text-xs"><span className="text-fg-muted">{i.item}</span><span>{formatCredits(i.credits)}</span></li>)}
          <li className="flex justify-between border-t border-line pt-1 font-medium"><span>Por vídeo</span><span>{formatCredits(q.per_video)}</span></li>
        </ul>
        <p>{q.pending} vídeo(s) pendente(s) · total previsto <b>{formatCredits(q.total)}</b> · seu saldo <b>{formatCredits(q.balance)}</b></p>
        <p className="text-xs text-fg-muted">Os créditos são reservados vídeo a vídeo, no início de cada produção. Falhas técnicas são estornadas integralmente.</p>
        <fieldset className="space-y-2">
          <label className={`flex items-start gap-2 rounded-lg border p-2 ${q.sufficient ? "border-line" : "border-line opacity-50"}`}>
            <input type="radio" disabled={!q.sufficient} checked={strategy === "all"} onChange={() => setStrategy("all")} className="mt-1 accent-[var(--color-brand)]" />
            <span>Produzir todos os vídeos pendentes{!q.sufficient && " (saldo insuficiente)"}</span>
          </label>
          <label className={`flex items-start gap-2 rounded-lg border p-2 ${q.affordable ? "border-line" : "border-line opacity-50"}`}>
            <input type="radio" disabled={!q.affordable} checked={strategy === "partial"} onChange={() => setStrategy("partial")} className="mt-1 accent-[var(--color-brand)]" />
            <span>Execução parcial: produzir na ordem enquanto houver saldo (cerca de {q.affordable} vídeo(s)); os demais ficam marcados como “sem saldo”.</span>
          </label>
        </fieldset>
        {!q.affordable && <p className="text-amber-300">Saldo insuficiente até para um vídeo. <Link href="/app/creditos" className="underline">Comprar créditos</Link></p>}
      </div>
    </ConfirmDialog>
  );
}

function ItemRow({ b, it, idx, items }: { b: Batch; it: BatchItem; idx: number; items: BatchItem[] }) {
  const act = useBatchAction(b.id);
  const [label, variant] = ITEM_STATUS[it.status];
  const move = (dir: -1 | 1) => {
    const ids = items.map((i) => i.id);
    [ids[idx], ids[idx + dir]] = [ids[idx + dir], ids[idx]];
    act.mutate({ path: "/order", method: "PUT", body: { ids } }, { onError: (e) => toast.error("Não foi possível reordenar", errorMessage(e)) });
  };
  const movable = it.status === "pending";
  return (
    <li className="flex flex-col gap-3 rounded-xl border border-line bg-card p-3 sm:flex-row sm:items-center">
      <span className="w-6 shrink-0 text-center text-xs text-fg-muted">{idx + 1}</span>
      <div className="aspect-video w-24 shrink-0 overflow-hidden rounded-lg border border-line bg-bg">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {it.project?.thumbnail_url && <img src={it.project.thumbnail_url} alt="" className="h-full w-full object-cover" />}
      </div>
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-2"><p className="truncate text-sm font-medium">{it.theme}</p><Badge variant={variant}>{label}</Badge>
          {it.attempts > 1 && <span className="text-xs text-fg-muted">tentativa {it.attempts}</span>}</div>
        {it.status === "running" && (
          <div><div className="h-1.5 rounded-full bg-bg"><div className="h-1.5 rounded-full bg-brand transition-all" style={{ width: `${it.progress}%` }} /></div>
            <p className="mt-0.5 text-xs text-fg-muted">{it.progress}%{it.stage ? ` · ${it.stage}` : ""}</p></div>
        )}
        {it.error_message && <p className="flex gap-1 text-xs text-red-300"><AlertTriangle className="mt-0.5 size-3 shrink-0" />{it.error_message}</p>}
      </div>
      <div className="flex shrink-0 items-center gap-1">
        {it.project && <Link href={`/app/youtube/produzir/${it.project.id}`} className="inline-flex items-center gap-1 px-2 text-xs text-brand-light underline"><ExternalLink className="size-3" />Abrir</Link>}
        {["failed", "insufficient_balance", "cancelled"].includes(it.status) && (
          <Button size="sm" variant="outline" disabled={act.isPending} onClick={() => act.mutate({ path: "/retry", body: { item_id: it.id } }, {
            onSuccess: () => toast.success("Vídeo voltou para a fila. Retome o lote para produzi-lo."), onError: (e) => toast.error("Não foi possível reprocessar", errorMessage(e)) })}>
            <RefreshCw className="size-3.5" />Reprocessar</Button>
        )}
        <Button size="icon" variant="ghost" aria-label="Mover para cima" disabled={!movable || idx === 0 || act.isPending} onClick={() => move(-1)}><ArrowUp className="size-4" /></Button>
        <Button size="icon" variant="ghost" aria-label="Mover para baixo" disabled={!movable || idx === items.length - 1 || act.isPending} onClick={() => move(1)}><ArrowDown className="size-4" /></Button>
        <Button size="icon" variant="ghost" aria-label="Remover do lote" disabled={!["pending", "failed", "insufficient_balance", "cancelled"].includes(it.status) || act.isPending}
          onClick={() => act.mutate({ path: `/items/${it.id}`, method: "DELETE" }, { onError: (e) => toast.error("Não foi possível remover", errorMessage(e)) })}><Trash2 className="size-4" /></Button>
      </div>
    </li>
  );
}

function ConfigEditor({ b }: { b: Batch }) {
  const act = useBatchAction(b.id);
  const [cfg, setCfg] = React.useState<BatchConfig>(b.config);
  const [channel, setChannel] = React.useState(b.channel_id ?? "");
  const editable = b.status === "draft" || b.status === "paused";
  if (!editable) {
    return (
      <p className="text-sm text-fg-muted">
        {b.labels.channel ?? "Sem canal"} · molde {b.labels.template ?? "padrão"} · estilo {b.labels.style ?? "do molde"} · {Math.round(b.config.duration_seconds / 60)} min por vídeo · {b.config.language}
        {b.config.voice ? ` · voz ${b.config.voice}` : ""}{b.status === "running" && " — pause o lote para alterar."}
      </p>
    );
  }
  return (
    <div className="space-y-3">
      <BatchConfigFields value={cfg} onChange={setCfg} channelId={channel} onChannel={setChannel} />
      <Button size="sm" variant="outline" loading={act.isPending} onClick={() => act.mutate({ method: "PATCH", body: { config: cfg, channel_id: channel || null } }, {
        onSuccess: () => toast.success("Configuração salva para os vídeos pendentes."), onError: (e) => toast.error("Não foi possível salvar", errorMessage(e)) })}>
        <Save className="size-3.5" />Salvar configuração</Button>
    </div>
  );
}

function Detail({ b }: { b: Batch }) {
  const router = useRouter();
  const act = useBatchAction(b.id);
  const [start, setStart] = React.useState(false);
  const [cancel, setCancel] = React.useState(false);
  const [del, setDel] = React.useState(false);
  const [add, setAdd] = React.useState("");
  const items = b.items ?? [];
  const [label, variant] = BATCH_STATUS[b.status];
  const c = b.counts;
  const retryable = c.failed + c.insufficient_balance;
  return (
    <div className="space-y-5">
      <Link href="/app/youtube/lote" className="inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-fg"><ArrowLeft className="size-4" />Lotes</Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">{b.name}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-fg-muted">
            <Badge variant={variant}>{label}</Badge>
            {b.strategy === "partial" && b.started_at && <Badge variant="secondary">Execução parcial</Badge>}
            {b.started_at && <span>Iniciado em {formatDateTime(b.started_at)}</span>}
            {b.finished_at && <span>· Encerrado em {formatDateTime(b.finished_at)}</span>}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {(b.status === "draft" || b.status === "paused") && c.pending > 0 && <Button onClick={() => setStart(true)}><Play className="size-4" />{b.status === "paused" ? "Retomar" : "Iniciar lote"}</Button>}
          {b.status === "running" && <Button variant="outline" disabled={act.isPending} onClick={() => act.mutate({ path: "/pause" }, { onSuccess: () => toast.success("Lote pausado: o vídeo em produção termina normalmente."), onError: (e) => toast.error("Não foi possível pausar", errorMessage(e)) })}><Pause className="size-4" />Pausar</Button>}
          {retryable > 0 && <Button variant="outline" disabled={act.isPending} onClick={() => act.mutate({ path: "/retry", body: {} }, { onSuccess: () => toast.success("Vídeos com falha voltaram para a fila."), onError: (e) => toast.error("Não foi possível reprocessar", errorMessage(e)) })}><RefreshCw className="size-4" />Reprocessar falhas ({retryable})</Button>}
          {!["completed", "cancelled"].includes(b.status) && c.pending > 0 && <Button variant="ghost" onClick={() => setCancel(true)}><Ban className="size-4" />Cancelar pendentes</Button>}
          {c.running === 0 && <Button variant="ghost" size="icon" aria-label="Excluir lote" onClick={() => setDel(true)}><Trash2 className="size-4" /></Button>}
        </div>
      </div>

      <section className="rounded-2xl border border-line bg-card p-5">
        <div className="flex justify-between text-sm"><span>Progresso geral</span><span className="tabular-nums">{b.overall_progress}%</span></div>
        <div className="mt-2 h-2 rounded-full bg-bg"><div className="h-2 rounded-full bg-brand transition-all" style={{ width: `${b.overall_progress}%` }} /></div>
        <p className="mt-2 text-xs text-fg-muted">
          {c.completed} concluído(s) · {c.running} produzindo · {c.pending} na fila{c.failed ? ` · ${c.failed} com falha` : ""}{c.insufficient_balance ? ` · ${c.insufficient_balance} sem saldo` : ""}{c.cancelled ? ` · ${c.cancelled} cancelado(s)` : ""}
        </p>
        {b.quote && c.pending > 0 && (
          <p className="mt-3 text-sm">Custo previsto dos pendentes: <b>{formatCredits(b.quote.total)}</b> ({formatCredits(b.quote.per_video)} por vídeo) · saldo {formatCredits(b.quote.balance)}
            {!b.quote.sufficient && <span className="text-amber-300"> · saldo insuficiente para todos</span>}</p>
        )}
      </section>

      <section className="rounded-2xl border border-line bg-card p-5">
        <h2 className="mb-3 text-sm font-semibold">Configuração dos vídeos</h2>
        <ConfigEditor key={JSON.stringify([b.config, b.channel_id, b.status])} b={b} />
      </section>

      <section className="space-y-3">
        <h2 className="text-sm font-semibold">Vídeos do lote ({items.length})</h2>
        <ol className="space-y-2">{items.map((it, i) => <ItemRow key={it.id} b={b} it={it} idx={i} items={items} />)}</ol>
        <div className="rounded-2xl border border-line bg-card p-4">
          <Textarea rows={3} value={add} onChange={(e) => setAdd(e.target.value)} placeholder="Adicionar ideias (uma por linha)" />
          <div className="mt-2 flex justify-end">
            <Button size="sm" variant="outline" disabled={!add.trim() || act.isPending} onClick={() => act.mutate({ path: "/items", body: { import_text: add } }, {
              onSuccess: () => { setAdd(""); toast.success("Ideias adicionadas ao lote."); }, onError: (e) => toast.error("Não foi possível adicionar", errorMessage(e)) })}>
              <Plus className="size-3.5" />Adicionar</Button>
          </div>
        </div>
      </section>

      {b.quote && <StartDialog key={`${b.quote.total}-${b.quote.balance}`} b={b} open={start} onOpenChange={setStart} />}
      <ConfirmDialog open={cancel} onOpenChange={setCancel} title="Cancelar os vídeos pendentes?" confirmLabel="Cancelar pendentes" destructive loading={act.isPending}
        description="O vídeo em produção termina normalmente. Os pendentes não serão produzidos nem cobrados; depois é possível reprocessá-los."
        onConfirm={() => act.mutate({ path: "/cancel" }, { onSuccess: () => { toast.success("Pendentes cancelados."); setCancel(false); }, onError: (e) => toast.error("Não foi possível cancelar", errorMessage(e)) })} />
      <ConfirmDialog open={del} onOpenChange={setDel} title="Excluir este lote?" confirmLabel="Excluir" destructive loading={act.isPending}
        description="As produções já criadas continuam em Meus Projetos."
        onConfirm={() => act.mutate({ method: "DELETE" }, { onSuccess: () => { toast.success("Lote excluído."); router.push("/app/youtube/lote"); }, onError: (e) => toast.error("Não foi possível excluir", errorMessage(e)) })} />
    </div>
  );
}

export default function BatchPage() {
  const params = useParams<{ id: string }>();
  const q = useBatch(params?.id);
  if (q.error) return <ErrorAlert error={q.error} />;
  if (!q.data) return <Skeleton className="h-96 rounded-2xl" />;
  return <Detail b={q.data} />;
}
