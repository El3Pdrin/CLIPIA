"use client";
import * as React from "react";
import { AlertTriangle, ExternalLink, Heart, Lightbulb, Search, SlidersHorizontal, Trash2 } from "lucide-react";
import { ErrorAlert, errorMessage } from "@/components/api-error";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { NativeSelect } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import {
  AnalysisView,
  AnalyzeButton,
  CompareDialog,
  ResultCard,
  ResultDialog,
  ScorePill,
  referenceOf,
} from "@/components/youtube/idea-ui";
import {
  useCreateIdea,
  useDeleteIdea,
  useIdeaSearch,
  useIdeas,
  useIdeasConfig,
  useUpdateIdea,
  useYoutubeChannels,
} from "@/hooks/use-youtube";
import { formatDate } from "@/lib/format";
import type { IdeaSearchFilters, IdeaSearchResult, YoutubeIdea } from "@/lib/types";
import { cn } from "@/lib/utils";

const COUNTRIES = [["", "Todos os países"], ["BR", "Brasil"], ["PT", "Portugal"], ["US", "Estados Unidos"], ["ES", "Espanha"], ["MX", "México"], ["AR", "Argentina"], ["GB", "Reino Unido"]];
const LANGS = [["", "Todos os idiomas"], ["pt", "Português"], ["en", "Inglês"], ["es", "Espanhol"]];
const PRESETS: [NonNullable<IdeaSearchFilters["preset"]>, string][] = [
  ["high_performance", "Alto desempenho"],
  ["small_channels", "Canais pequenos"],
  ["large_channels", "Canais grandes"],
  ["short", "Vídeos curtos"],
  ["long", "Vídeos longos"],
];
const STATUS_LABEL: Record<YoutubeIdea["status"], string> = {
  saved: "Salva",
  in_production: "Em produção",
  produced: "Produzida",
  archived: "Arquivada",
};

const num = (v: string) => (v.trim() === "" ? undefined : Math.max(0, Math.floor(Number(v))) || 0);

function SearchTab({ niches }: { niches: string[] }) {
  const search = useIdeaSearch();
  const create = useCreateIdea();
  const [f, setF] = React.useState<Record<string, string>>({ period: "any", duration: "any", sort: "relevance" });
  const [preset, setPreset] = React.useState<IdeaSearchFilters["preset"]>();
  const [advanced, setAdvanced] = React.useState(false);
  const [results, setResults] = React.useState<IdeaSearchResult[]>([]);
  const [next, setNext] = React.useState<string | null>(null);
  const [lastFilters, setLastFilters] = React.useState<IdeaSearchFilters | null>(null);
  const [open, setOpen] = React.useState<IdeaSearchResult | null>(null);
  const [compare, setCompare] = React.useState<IdeaSearchResult[]>([]);
  const [savingId, setSavingId] = React.useState<string | null>(null);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF((p) => ({ ...p, [k]: e.target.value }));

  const filters = (p = preset): IdeaSearchFilters => ({
    query: f.query || undefined, niche: f.niche || undefined, subniche: f.subniche || undefined, keyword: f.keyword || undefined,
    country: f.country || undefined, language: f.language || undefined,
    period: f.period as IdeaSearchFilters["period"], duration: f.duration as IdeaSearchFilters["duration"],
    sort: f.sort as IdeaSearchFilters["sort"], preset: p,
    min_views: num(f.min_views ?? ""), max_views: num(f.max_views ?? ""),
    min_subscribers: num(f.min_subscribers ?? ""), max_subscribers: num(f.max_subscribers ?? ""),
  });

  const run = (fl: IdeaSearchFilters, append = false) =>
    search.mutate(fl, {
      onSuccess: (d) => {
        setResults((prev) => (append ? [...prev, ...d.items.filter((i) => !prev.some((x) => x.video_id === i.video_id))] : d.items));
        setNext(d.next_page_token);
        setLastFilters(fl);
        if (!append) setCompare([]);
      },
      onError: (e) => toast.error("Não foi possível pesquisar", errorMessage(e)),
    });

  const submit = (e?: React.FormEvent) => {
    e?.preventDefault();
    run(filters());
  };

  const togglePreset = (p: NonNullable<IdeaSearchFilters["preset"]>) => {
    const np = preset === p ? undefined : p;
    setPreset(np);
    if (lastFilters) run(filters(np));
  };

  const save = (r: IdeaSearchResult) => {
    setSavingId(r.video_id);
    create.mutate(
      { title: r.title, topic: r.title, niche: f.niche || undefined, reference: referenceOf(r) },
      {
        onSuccess: () => toast.success("Ideia salva", "Veja em Ideias salvas."),
        onError: (e) => toast.error("Não foi possível salvar", errorMessage(e)),
        onSettled: () => setSavingId(null),
      },
    );
  };

  const toggleCompare = (r: IdeaSearchResult) =>
    setCompare((c) => (c.some((x) => x.video_id === r.video_id) ? c.filter((x) => x.video_id !== r.video_id) : [...c, r].slice(-2)));

  return (
    <div>
      <form onSubmit={submit} className="rounded-2xl border border-line bg-card p-4">
        <div className="grid gap-3 md:grid-cols-[2fr_1fr_1fr_auto]">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-fg-muted" />
            <Input className="pl-9" placeholder="Buscar assunto (ex.: mistérios de Marte)" value={f.query ?? ""} onChange={set("query")} maxLength={120} aria-label="Busca" />
          </div>
          <NativeSelect value={f.niche ?? ""} onChange={set("niche")} aria-label="Nicho">
            <option value="">Todos os nichos</option>
            {niches.map((x) => <option key={x} value={x}>{x}</option>)}
          </NativeSelect>
          <NativeSelect value={f.sort} onChange={set("sort")} aria-label="Ordenação">
            <option value="relevance">Mais relevantes</option>
            <option value="views">Mais visualizados</option>
            <option value="date">Mais recentes</option>
            <option value="relative">Maior desempenho relativo</option>
            <option value="small_first">Menos inscritos primeiro</option>
          </NativeSelect>
          <Button type="submit" loading={search.isPending}>Pesquisar</Button>
        </div>
        <button type="button" onClick={() => setAdvanced((v) => !v)} className="mt-3 inline-flex items-center gap-1.5 text-xs font-medium text-brand-light hover:underline" aria-expanded={advanced}>
          <SlidersHorizontal className="size-3.5" /> {advanced ? "Ocultar filtros" : "Mais filtros"}
        </button>
        {advanced && (
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Input placeholder="Subnicho" value={f.subniche ?? ""} onChange={set("subniche")} maxLength={60} aria-label="Subnicho" />
            <Input placeholder="Palavra-chave" value={f.keyword ?? ""} onChange={set("keyword")} maxLength={60} aria-label="Palavra-chave" />
            <NativeSelect value={f.country ?? ""} onChange={set("country")} aria-label="País">
              {COUNTRIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </NativeSelect>
            <NativeSelect value={f.language ?? ""} onChange={set("language")} aria-label="Idioma">
              {LANGS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </NativeSelect>
            <NativeSelect value={f.period} onChange={set("period")} aria-label="Período de publicação">
              <option value="any">Qualquer data</option>
              <option value="7d">Últimos 7 dias</option>
              <option value="30d">Últimos 30 dias</option>
              <option value="90d">Últimos 90 dias</option>
              <option value="365d">Último ano</option>
            </NativeSelect>
            <NativeSelect value={f.duration} onChange={set("duration")} aria-label="Duração">
              <option value="any">Qualquer duração</option>
              <option value="short">Curtos (até 4 min)</option>
              <option value="medium">Médios (4 a 20 min)</option>
              <option value="long">Longos (mais de 20 min)</option>
            </NativeSelect>
            <div className="grid grid-cols-2 gap-2">
              <Input type="number" min={0} placeholder="Views mín." value={f.min_views ?? ""} onChange={set("min_views")} aria-label="Visualizações mínimas" />
              <Input type="number" min={0} placeholder="Views máx." value={f.max_views ?? ""} onChange={set("max_views")} aria-label="Visualizações máximas" />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <Input type="number" min={0} placeholder="Inscritos mín." value={f.min_subscribers ?? ""} onChange={set("min_subscribers")} aria-label="Inscritos mínimos" />
              <Input type="number" min={0} placeholder="Inscritos máx." value={f.max_subscribers ?? ""} onChange={set("max_subscribers")} aria-label="Inscritos máximos" />
            </div>
          </div>
        )}
        <div className="mt-3 flex flex-wrap gap-2">
          {PRESETS.map(([k, l]) => (
            <button key={k} type="button" onClick={() => togglePreset(k)} aria-pressed={preset === k}
              className={cn("rounded-full border px-3 py-1 text-xs transition-colors", preset === k ? "border-brand bg-brand/20 text-fg" : "border-line text-fg-muted hover:text-fg")}>
              {l}
            </button>
          ))}
        </div>
      </form>

      {compare.length > 0 && (
        <div className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-brand/30 bg-brand/5 px-4 py-2 text-sm">
          <span>{compare.length === 1 ? "Selecione mais um vídeo para comparar." : "Dois vídeos selecionados."}</span>
          <Button size="sm" variant="ghost" onClick={() => setCompare([])}>Limpar</Button>
        </div>
      )}

      <div className="mt-5">
        {search.isPending && results.length === 0 ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-72 rounded-2xl" />)}
          </div>
        ) : results.length === 0 ? (
          <p className="rounded-2xl border border-dashed border-line px-6 py-12 text-center text-sm text-fg-muted">
            {lastFilters ? "Nenhum vídeo encontrado com esses filtros." : "Pesquise um assunto ou escolha um nicho para encontrar oportunidades de conteúdo."}
          </p>
        ) : (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
              {results.map((r) => (
                <ResultCard key={r.video_id} r={r} onOpen={() => setOpen(r)} onSave={() => save(r)} saving={savingId === r.video_id}
                  selected={compare.some((x) => x.video_id === r.video_id)} onToggleCompare={() => toggleCompare(r)} />
              ))}
            </div>
            {next && lastFilters && (
              <div className="mt-6 flex justify-center">
                <Button variant="outline" loading={search.isPending} onClick={() => run({ ...lastFilters, page_token: next }, true)}>Carregar mais</Button>
              </div>
            )}
          </>
        )}
      </div>

      <ResultDialog r={open} onClose={() => setOpen(null)} defaultNiche={f.niche} />
      <CompareDialog items={compare.length === 2 ? compare : []} onClose={() => setCompare([])} />
    </div>
  );
}

function IdeaRow({ idea, cost, channels, onRemove }: {
  idea: YoutubeIdea;
  cost: number | undefined;
  channels: { id: string; title: string }[];
  onRemove: () => void;
}) {
  const update = useUpdateIdea();
  const ideas = useIdeas();
  const [notes, setNotes] = React.useState(idea.notes);
  const [title, setTitle] = React.useState(idea.title);
  const [expanded, setExpanded] = React.useState(false);
  const ref = idea.reference ?? {};
  const patch = (body: Partial<YoutubeIdea>) =>
    update.mutate({ id: idea.id, ...body }, { onError: (e) => toast.error("Não foi possível salvar", errorMessage(e)) });

  return (
    <div className="rounded-2xl border border-line bg-card p-4">
      <div className="flex flex-col gap-4 md:flex-row">
        {ref.thumbnail_url && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={ref.thumbnail_url} alt="" className="aspect-video w-full shrink-0 rounded-xl object-cover md:w-48" referrerPolicy="no-referrer" />
        )}
        <div className="min-w-0 flex-1">
          <div className="flex items-start gap-2">
            <Input value={title} onChange={(e) => setTitle(e.target.value)} onBlur={() => title.trim() && title !== idea.title && patch({ title: title.trim() })}
              className="h-9 font-medium" maxLength={300} aria-label="Título da ideia" />
            <Button size="icon" variant="ghost" aria-pressed={idea.is_favorite} title={idea.is_favorite ? "Remover dos favoritos" : "Favoritar"}
              onClick={() => patch({ is_favorite: !idea.is_favorite })}>
              <Heart className={cn("size-4", idea.is_favorite && "fill-brand text-brand")} />
            </Button>
            <Button size="icon" variant="ghost" title="Excluir" onClick={onRemove}><Trash2 className="size-4 text-red-300" /></Button>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-fg-muted">
            {idea.niche && <span className="rounded-full bg-bg px-2 py-0.5 ring-1 ring-line">{idea.niche}</span>}
            <span>Salva em {formatDate(idea.created_at)}</span>
            {ref.opportunity && <ScorePill o={ref.opportunity} />}
            {ref.url && (
              <a href={ref.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-brand-light hover:underline">
                Referência original <ExternalLink className="size-3" />
              </a>
            )}
          </div>
          <div className="mt-3 grid gap-2 sm:grid-cols-2">
            <NativeSelect value={idea.status} onChange={(e) => patch({ status: e.target.value as YoutubeIdea["status"] })} aria-label="Status">
              {Object.entries(STATUS_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </NativeSelect>
            <NativeSelect value={idea.channel_id ?? ""} onChange={(e) => patch({ channel_id: e.target.value || null })} aria-label="Canal de destino">
              <option value="">Sem canal de destino</option>
              {channels.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
            </NativeSelect>
          </div>
          <Textarea className="mt-2" rows={2} placeholder="Observações, ângulo, tema…" value={notes} maxLength={5000}
            onChange={(e) => setNotes(e.target.value)} onBlur={() => notes !== idea.notes && patch({ notes })} aria-label="Observações" />
          <div className="mt-3 flex flex-wrap gap-2">
            <AnalyzeButton idea={idea} cost={cost} onDone={() => ideas.refetch()} />
            {ref.analysis && (
              <Button size="sm" variant="ghost" onClick={() => setExpanded((v) => !v)} aria-expanded={expanded}>
                {expanded ? "Ocultar análise" : "Ver análise"}
              </Button>
            )}
          </div>
          {expanded && ref.analysis && <div className="mt-3"><AnalysisView a={ref.analysis} mock={ref.analysis_is_mock} /></div>}
        </div>
      </div>
    </div>
  );
}

function SavedTab({ cost, onSearch }: { cost: number | undefined; onSearch: () => void }) {
  const q = useIdeas();
  const channels = useYoutubeChannels();
  const del = useDeleteIdea();
  const [filter, setFilter] = React.useState<"all" | "fav" | YoutubeIdea["status"]>("all");
  const [toRemove, setToRemove] = React.useState<YoutubeIdea | null>(null);
  const list = (q.data?.items ?? []).filter((i) => (filter === "all" ? true : filter === "fav" ? i.is_favorite : i.status === filter));
  const chans = (channels.data?.items ?? []).map((c) => ({ id: c.id, title: c.title }));

  return (
    <div>
      <div className="flex flex-wrap gap-2">
        {([["all", "Todas"], ["fav", "Favoritas"], ...Object.entries(STATUS_LABEL)] as [typeof filter, string][]).map(([k, l]) => (
          <button key={k} type="button" onClick={() => setFilter(k)} aria-pressed={filter === k}
            className={cn("rounded-full border px-3 py-1 text-xs", filter === k ? "border-brand bg-brand/20" : "border-line text-fg-muted hover:text-fg")}>
            {l}
          </button>
        ))}
      </div>
      {q.error && <ErrorAlert error={q.error} className="mt-4" />}
      <div className="mt-4 space-y-3">
        {q.isLoading ? (
          <Skeleton className="h-40 rounded-2xl" />
        ) : list.length === 0 && filter !== "all" ? (
          <p className="rounded-2xl border border-dashed border-line px-6 py-12 text-center text-sm text-fg-muted">Nenhuma ideia neste filtro.</p>
        ) : list.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-line px-6 py-10 text-center">
            <Lightbulb className="mx-auto size-8 text-brand-light" />
            <p className="mt-3 font-medium">Comece pelo Caçador de Ideias</p>
            <ul className="mx-auto mt-3 max-w-md space-y-1 text-left text-sm text-fg-muted">
              <li>1. Pesquise um assunto e veja vídeos com dados reais do YouTube (visualizações, idade, duração).</li>
              <li>2. Salve as ideias que fazem sentido para o seu canal e marque as favoritas.</li>
              <li>3. Peça uma análise com IA ou transforme a ideia em uma produção original.</li>
            </ul>
            <Button className="mt-5" onClick={onSearch}><Search className="size-4" />Pesquisar ideias</Button>
          </div>
        ) : (
          list.map((i) => <IdeaRow key={i.id} idea={i} cost={cost} channels={chans} onRemove={() => setToRemove(i)} />)
        )}
      </div>
      <ConfirmDialog
        open={toRemove !== null}
        onOpenChange={(v) => !v && setToRemove(null)}
        title="Excluir ideia?"
        description="A ideia e a análise salva serão removidas."
        confirmLabel="Excluir"
        destructive
        loading={del.isPending}
        onConfirm={() => toRemove && del.mutate(toRemove.id, { onSuccess: () => setToRemove(null), onError: (e) => toast.error("Não foi possível excluir", errorMessage(e)) })}
      />
    </div>
  );
}

export default function IdeasPage() {
  const cfg = useIdeasConfig();
  const ideas = useIdeas();
  const [tab, setTab] = React.useState<"search" | "saved">("search");
  const count = ideas.data?.items.length;

  return (
    <div>
      <h1 className="text-2xl font-semibold tracking-tight">Caçador de Ideias</h1>
      <p className="mt-1 max-w-2xl text-sm text-fg-muted">Descubra assuntos e vídeos com bom desempenho no YouTube para inspirar produções originais.</p>

      <div className="mt-5 flex gap-1 border-b border-line" role="tablist">
        {([["search", "Pesquisar"], ["saved", `Ideias salvas${count ? ` (${count})` : ""}`]] as const).map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
            className={cn("border-b-2 px-3 py-2 text-sm", tab === k ? "border-brand text-fg" : "border-transparent text-fg-muted hover:text-fg")}>
            {l}
          </button>
        ))}
      </div>

      <div className="mt-5">
        {tab === "saved" ? (
          <SavedTab cost={cfg.data?.analysis_cost} onSearch={() => setTab("search")} />
        ) : cfg.isLoading ? (
          <Skeleton className="h-40 rounded-2xl" />
        ) : cfg.data && !cfg.data.available ? (
          <div className="flex items-start gap-3 rounded-2xl border border-line bg-card p-5">
            <AlertTriangle className="mt-0.5 size-5 shrink-0 text-amber-300" />
            <div>
              <p className="font-medium">Pesquisa no YouTube indisponível</p>
              <p className="mt-1 text-sm text-fg-muted">{cfg.data.message} Suas ideias salvas continuam acessíveis.</p>
            </div>
          </div>
        ) : (
          <SearchTab niches={cfg.data?.niches ?? []} />
        )}
      </div>
    </div>
  );
}
