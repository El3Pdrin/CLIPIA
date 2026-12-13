"use client";
/** Componentes do Caçador de Ideias: card de resultado, índice de oportunidade, detalhe, análise e comparação. */
import * as React from "react";
import { BookmarkPlus, ExternalLink, GitCompare, Heart, Info, Loader2, Sparkles } from "lucide-react";
import { errorMessage } from "@/components/api-error";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { toast } from "@/components/ui/toast";
import { useAnalyzeIdea, useCreateIdea } from "@/hooks/use-youtube";
import { useJob } from "@/hooks/use-projects";
import { formatCredits, formatDate, formatNumber, formatSeconds } from "@/lib/format";
import type { IdeaAnalysis, IdeaSearchResult, Opportunity, YoutubeIdea } from "@/lib/types";
import { cn } from "@/lib/utils";

export const n = (v: number | null | undefined) => (v === null || v === undefined ? "Indisponível" : formatNumber(v));

export function scoreTone(score: number | null) {
  if (score === null) return "bg-bg text-fg-muted ring-line";
  if (score >= 75) return "bg-brand/25 text-brand-light ring-brand/50";
  if (score >= 50) return "bg-brand/10 text-fg ring-brand/25";
  return "bg-bg text-fg-muted ring-line";
}

export function ScorePill({ o, className }: { o: Opportunity; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1", scoreTone(o.score), className)}
      title={o.label}>
      {o.score === null ? "—" : `${o.score}/100`}
    </span>
  );
}

export function referenceOf(r: IdeaSearchResult): Partial<IdeaSearchResult> {
  const { video_id, title, description, channel_id, channel_title, published_at, thumbnail_url, duration_seconds, views,
    likes, comments, channel_subscribers, url, opportunity } = r;
  return { video_id, title, description, channel_id, channel_title, published_at, thumbnail_url, duration_seconds, views,
    likes, comments, channel_subscribers, url, opportunity };
}

export function ResultCard({ r, onOpen, onSave, saving, selected, onToggleCompare }: {
  r: IdeaSearchResult;
  onOpen: () => void;
  onSave: () => void;
  saving: boolean;
  selected: boolean;
  onToggleCompare: () => void;
}) {
  return (
    <div className={cn("group flex flex-col overflow-hidden rounded-2xl border bg-card transition-colors", selected ? "border-brand" : "border-line hover:border-brand/50")}>
      <button type="button" onClick={onOpen} className="relative block aspect-video w-full overflow-hidden bg-bg text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand">
        {r.thumbnail_url && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={r.thumbnail_url} alt="" className="size-full object-cover transition-transform duration-500 group-hover:scale-[1.03]" referrerPolicy="no-referrer" loading="lazy" />
        )}
        {r.duration_seconds !== null && (
          <span className="absolute bottom-2 right-2 rounded bg-black/80 px-1.5 py-0.5 text-[11px] font-medium text-white">{formatSeconds(r.duration_seconds)}</span>
        )}
        <ScorePill o={r.opportunity} className="absolute left-2 top-2 backdrop-blur" />
      </button>
      <div className="flex flex-1 flex-col p-3">
        <button type="button" onClick={onOpen} className="line-clamp-2 text-left text-sm font-medium hover:text-brand-light">{r.title}</button>
        <div className="mt-1.5 flex items-center gap-2 text-xs text-fg-muted">
          {r.channel_thumbnail_url && (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={r.channel_thumbnail_url} alt="" className="size-4 rounded-full" referrerPolicy="no-referrer" />
          )}
          <span className="truncate">{r.channel_title}</span>
          <span>·</span>
          <span className="shrink-0">{r.channel_subscribers === null ? "inscritos ocultos" : `${formatNumber(r.channel_subscribers)} inscritos`}</span>
        </div>
        <div className="mt-2 grid grid-cols-3 gap-1 text-[11px] text-fg-muted">
          <span><b className="text-fg">{r.views === null ? "—" : formatNumber(r.views)}</b> views</span>
          <span><b className="text-fg">{r.relative_performance === null ? "—" : `${r.relative_performance}x`}</b> canal</span>
          <span>{formatDate(r.published_at)}</span>
        </div>
        <div className="mt-auto flex items-center gap-1 pt-3">
          <Button size="sm" variant="outline" className="h-8 flex-1" onClick={onSave} loading={saving}>
            <BookmarkPlus className="size-4" /> Salvar
          </Button>
          <Button size="sm" variant={selected ? "default" : "ghost"} className="h-8" onClick={onToggleCompare} title="Comparar" aria-pressed={selected}>
            <GitCompare className="size-4" />
          </Button>
          <Button asChild size="sm" variant="ghost" className="h-8" title="Abrir no YouTube">
            <a href={r.url} target="_blank" rel="noopener noreferrer"><ExternalLink className="size-4" /></a>
          </Button>
        </div>
      </div>
    </div>
  );
}

export function OpportunityExplain({ o }: { o: Opportunity }) {
  return (
    <div className="rounded-xl border border-line bg-bg/40 p-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-xs text-fg-muted">Índice de Oportunidade</p>
          <p className="text-2xl font-semibold">{o.score === null ? "—" : `${o.score}/100`} <span className="text-sm font-normal text-fg-muted">{o.label}</span></p>
        </div>
      </div>
      <div className="mt-3 space-y-2">
        {o.factors.map((f) => (
          <div key={f.key}>
            <div className="flex justify-between text-[11px] text-fg-muted"><span>{f.label}</span><span>{f.points}/{f.max}</span></div>
            <div className="mt-1 h-1.5 rounded-full bg-bg"><div className="h-full rounded-full bg-brand" style={{ width: `${(f.points / f.max) * 100}%` }} /></div>
          </div>
        ))}
      </div>
      {o.reasons.length > 0 && (
        <ul className="mt-3 list-disc space-y-1 pl-4 text-sm">{o.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      )}
      {o.missing.length > 0 && (
        <p className="mt-3 text-[11px] text-fg-muted">Sem dados para: {o.missing.join("; ")}.</p>
      )}
      <p className="mt-2 flex items-start gap-1.5 text-[11px] text-fg-muted">
        <Info className="mt-0.5 size-3 shrink-0" /> Estimativa baseada em dados públicos do YouTube. Não representa garantia de resultado.
      </p>
    </div>
  );
}

export function ResultDialog({ r, onClose, defaultNiche }: { r: IdeaSearchResult | null; onClose: () => void; defaultNiche?: string }) {
  const create = useCreateIdea();
  const save = (favorite: boolean) =>
    r &&
    create.mutate(
      { title: r.title, topic: r.title, niche: defaultNiche, is_favorite: favorite, reference: referenceOf(r) },
      { onSuccess: () => toast.success(favorite ? "Adicionada aos favoritos" : "Ideia salva", "Veja em Ideias salvas."), onError: (e) => toast.error("Não foi possível salvar", errorMessage(e)) },
    );
  return (
    <Dialog open={r !== null} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[90dvh] max-w-3xl overflow-y-auto">
        {r && (
          <>
            <DialogTitle className="pr-6">{r.title}</DialogTitle>
            <DialogDescription>
              {r.channel_title} · publicado em {formatDate(r.published_at)}
            </DialogDescription>
            <div className="mt-4 grid gap-4 md:grid-cols-[1.1fr_1fr]">
              <div>
                {r.thumbnail_url && (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={r.thumbnail_url} alt="" className="aspect-video w-full rounded-xl object-cover" referrerPolicy="no-referrer" />
                )}
                <dl className="mt-3 grid grid-cols-2 gap-2 text-sm">
                  {[
                    ["Visualizações", n(r.views)],
                    ["Curtidas", n(r.likes)],
                    ["Comentários", n(r.comments)],
                    ["Duração", r.duration_seconds === null ? "Indisponível" : formatSeconds(r.duration_seconds)],
                    ["Inscritos do canal", r.channel_subscribers === null ? "Ocultos/indisponíveis" : formatNumber(r.channel_subscribers)],
                    ["Média do canal", n(r.channel_avg_views)],
                  ].map(([k, v]) => (
                    <div key={k} className="rounded-lg border border-line bg-bg/40 p-2">
                      <dt className="text-[11px] text-fg-muted">{k}</dt>
                      <dd className="font-medium">{v}</dd>
                    </div>
                  ))}
                </dl>
                <div className="mt-3 flex flex-wrap gap-2">
                  <a href={r.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-sm text-brand-light hover:underline">
                    Abrir vídeo original <ExternalLink className="size-3.5" />
                  </a>
                  {r.channel_url && (
                    <a href={r.channel_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-sm text-fg-muted hover:text-fg">
                      Ver canal <ExternalLink className="size-3.5" />
                    </a>
                  )}
                </div>
              </div>
              <OpportunityExplain o={r.opportunity} />
            </div>
            <div className="mt-5 flex flex-wrap gap-2 border-t border-line pt-4">
              <Button onClick={() => save(false)} loading={create.isPending}><BookmarkPlus className="size-4" /> Salvar como ideia</Button>
              <Button variant="outline" onClick={() => save(true)} disabled={create.isPending}><Heart className="size-4" /> Favoritar</Button>
              <p className="w-full text-xs text-fg-muted">Para a análise por IA, salve a ideia e use “Analisar com IA” em Ideias salvas.</p>
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

export function CompareDialog({ items, onClose }: { items: IdeaSearchResult[]; onClose: () => void }) {
  const rows: [string, (r: IdeaSearchResult) => string][] = [
    ["Índice de Oportunidade", (r) => (r.opportunity.score === null ? "—" : `${r.opportunity.score}/100`)],
    ["Visualizações", (r) => n(r.views)],
    ["Curtidas", (r) => n(r.likes)],
    ["Comentários", (r) => n(r.comments)],
    ["Inscritos do canal", (r) => (r.channel_subscribers === null ? "Ocultos" : formatNumber(r.channel_subscribers))],
    ["Desempenho x canal", (r) => (r.relative_performance === null ? "—" : `${r.relative_performance}x`)],
    ["Duração", (r) => (r.duration_seconds === null ? "—" : formatSeconds(r.duration_seconds))],
    ["Publicado", (r) => formatDate(r.published_at)],
  ];
  return (
    <Dialog open={items.length === 2} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-3xl">
        <DialogTitle>Comparar vídeos</DialogTitle>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr>
                <th className="w-40" />
                {items.map((r) => (
                  <th key={r.video_id} className="p-2 text-left align-top font-medium">
                    <span className="line-clamp-2">{r.title}</span>
                    <span className="block text-xs font-normal text-fg-muted">{r.channel_title}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(([label, fn]) => (
                <tr key={label} className="border-t border-line">
                  <td className="p-2 text-fg-muted">{label}</td>
                  {items.map((r) => <td key={r.video_id} className="p-2 tabular-nums">{fn(r)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">{label}</p>
      <div className="mt-1 text-sm">{children}</div>
    </div>
  );
}

export function AnalysisView({ a, mock }: { a: IdeaAnalysis; mock?: boolean }) {
  return (
    <div className="space-y-3 rounded-xl border border-brand/25 bg-brand/5 p-4">
      {mock && <Badge variant="warning">Conteúdo de demonstração (provedor simulado)</Badge>}
      <Field label="Assunto central">{a.central_subject}</Field>
      <Field label="Proposta">{a.proposal}</Field>
      <Field label="Público-alvo provável">{a.target_audience}</Field>
      <Field label="Como o título desperta interesse">{a.title_hook}</Field>
      <Field label="Estrutura narrativa">{a.narrative_structure}</Field>
      <Field label="Possíveis motivos do desempenho"><ul className="list-disc pl-4">{a.performance_reasons.map((x) => <li key={x}>{x}</li>)}</ul></Field>
      <Field label="Formato">{a.format}</Field>
      <Field label="Como criar uma abordagem original">{a.original_approach}</Field>
      <Field label="Temas relacionados"><div className="flex flex-wrap gap-1.5">{a.related_topics.map((t) => <Badge key={t} variant="secondary">{t}</Badge>)}</div></Field>
      <Field label="Novas ideias">
        <ul className="space-y-2">{a.new_ideas.map((i) => <li key={i.title}><b>{i.title}</b><span className="block text-fg-muted">{i.angle}</span></li>)}</ul>
      </Field>
      <p className="text-[11px] text-fg-muted">Análise gerada por IA a partir de dados públicos. Use como inspiração; não copie o conteúdo original.</p>
    </div>
  );
}

export function AnalyzeButton({ idea, cost, onDone }: { idea: YoutubeIdea; cost: number | undefined; onDone: () => void }) {
  const analyze = useAnalyzeIdea();
  const [jobId, setJobId] = React.useState<string | null>(null);
  const [confirm, setConfirm] = React.useState(false);
  const job = useJob(jobId, (j) => {
    setJobId(null);
    if (j.status === "succeeded") toast.success("Análise concluída");
    else toast.error("A análise não foi concluída", j.error_message ?? undefined);
    onDone();
  });
  const busy = analyze.isPending || jobId !== null;
  if (!idea.reference?.video_id) return null;
  return (
    <>
      <Button size="sm" variant="outline" onClick={() => setConfirm(true)} disabled={busy || cost === undefined}>
        {busy ? <Loader2 className="size-4 animate-spin" /> : <Sparkles className="size-4" />}
        {busy ? `Analisando${job.data ? ` ${job.data.progress}%` : "…"}` : idea.reference.analysis ? "Analisar de novo" : "Analisar com IA"}
      </Button>
      <Dialog open={confirm} onOpenChange={setConfirm}>
        <DialogContent className="max-w-md">
          <DialogTitle>Analisar com IA</DialogTitle>
          <DialogDescription>
            A IA analisa o vídeo de referência e sugere abordagens originais. Custo: <b>{formatCredits(cost ?? 0)}</b>, debitados da sua carteira. Se houver falha técnica, os créditos são devolvidos.
          </DialogDescription>
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setConfirm(false)}>Cancelar</Button>
            <Button
              loading={analyze.isPending}
              onClick={() =>
                analyze.mutate(idea.id, {
                  onSuccess: (j) => {
                    setConfirm(false);
                    if (j.status === "queued" || j.status === "running") setJobId(j.id);
                    else {
                      if (j.status === "succeeded") toast.success("Análise concluída");
                      else toast.error("A análise não foi concluída", j.error_message ?? undefined);
                      onDone();
                    }
                  },
                  onError: (e) => toast.error("Não foi possível analisar", errorMessage(e)),
                })
              }
            >
              Confirmar ({formatCredits(cost ?? 0)})
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
