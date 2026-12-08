"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle, BarChart3, ExternalLink, Info, KeyRound, RefreshCw, Tv, X } from "lucide-react";
import { ErrorAlert, errorMessage } from "@/components/api-error";
import { Bars, DivergingBars, HBars, LineChart } from "@/components/youtube/analytics-charts";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toast";
import { useAnalytics, useAnalyticsVideo, useAuthorizeAnalytics, useSyncAnalytics, type AnalyticsQuery } from "@/hooks/use-youtube";
import { formatDate, formatDateTime, formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { AnalyticsReport, AnalyticsTotals } from "@/lib/types";

const PERIODS: [string, string][] = [["7", "7 dias"], ["28", "28 dias"], ["90", "90 dias"], ["365", "365 dias"], ["custom", "Personalizado"]];
const OAUTH_ERRORS: Record<string, string> = {
  negado: "A autorização foi cancelada ou recusada no Google.", estado: "A autorização expirou. Tente novamente.",
  sessao: "Sua sessão expirou. Entre novamente e tente de novo.", google: "O Google não respondeu como esperado. Tente novamente.",
  escopo: "É preciso permitir o acesso aos dados do canal.", sem_canal: "A conta Google escolhida não possui um canal.",
  limite: "Você atingiu o limite de canais conectados.",
};
const day = (iso: string) => { const [, m, d] = iso.split("-"); return `${d}/${m}`; };
const month = (k: string) => { const [y, m] = k.split("-"); return `${m}/${y.slice(2)}`; };
const dur = (s: number | null | undefined) => (s == null ? "—" : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`);
const hours = (min: number) => formatNumber(Math.round(min / 60));
const usd = (v: number) => v.toLocaleString("pt-BR", { style: "currency", currency: "USD" });

function Delta({ cur, prev }: { cur: number; prev: number | undefined }) {
  if (prev === undefined || prev === 0) return null;
  const pct = ((cur - prev) / Math.abs(prev)) * 100;
  return <span className={cn("text-xs", pct >= 0 ? "text-emerald-300" : "text-orange-300")}>{pct >= 0 ? "▲" : "▼"} {Math.abs(pct).toFixed(1)}% vs. período anterior</span>;
}

function Tile({ label, value, sub, children }: { label: string; value: React.ReactNode; sub?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="rounded-2xl border border-line bg-card p-4">
      <p className="text-xs text-fg-muted">{label}</p>
      <p className="mt-1 text-2xl font-bold tabular-nums">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-fg-muted">{sub}</p>}
      {children}
    </div>
  );
}

function Panel({ title, children, note }: { title: string; children: React.ReactNode; note?: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-card p-5">
      <h2 className="mb-4 text-sm font-semibold">{title}</h2>
      {children}
      {note && <p className="mt-3 text-xs text-fg-muted">{note}</p>}
    </section>
  );
}

function Authorize({ channelId, revenue, label }: { channelId?: string; revenue?: boolean; label: string }) {
  const auth = useAuthorizeAnalytics();
  return (
    <Button size="sm" variant={revenue ? "outline" : "default"} loading={auth.isPending}
      onClick={() => auth.mutate({ channel_id: channelId, revenue: !!revenue }, { onError: (e) => toast.error("Não foi possível iniciar a autorização", errorMessage(e)) })}>
      <KeyRound className="size-3.5" />{label}
    </Button>
  );
}

function VideoDetail({ videoId, q, onClose }: { videoId: string; q: AnalyticsQuery; onClose: () => void }) {
  const d = useAnalyticsVideo(videoId, q);
  return (
    <Panel title={d.data ? `Vídeo: ${d.data.video.title || videoId}` : "Detalhe do vídeo"}>
      <button type="button" aria-label="Fechar detalhe" onClick={onClose} className="float-right -mt-10 text-fg-muted hover:text-fg"><X className="size-4" /></button>
      {d.isLoading ? <Skeleton className="h-40" /> : d.error ? <ErrorAlert error={d.error} /> : d.data && (
        <div className="grid gap-6 lg:grid-cols-2">
          <div>
            <p className="mb-2 text-xs text-fg-muted">Visualizações por dia</p>
            {d.data.series.length ? (
              <LineChart points={d.data.series.map((s) => ({ key: s.day, label: day(s.day), value: s.views }))} format={formatNumber} height={150} yLabel="Visualizações por dia do vídeo" />
            ) : <p className="text-sm text-fg-muted">Sem visualizações registradas no período.</p>}
          </div>
          <div>
            <p className="mb-2 text-xs text-fg-muted">Retenção do público (% que ainda assiste em cada ponto do vídeo)</p>
            {d.data.retention ? (
              <LineChart points={d.data.retention.map((r) => ({ key: String(r.position), label: `${Math.round((r.position ?? 0) * 100)}%`, value: r.watch_ratio === null ? null : Math.round(r.watch_ratio * 1000) / 10 }))}
                format={(v) => `${v}%`} height={150} yLabel="Retenção do público" />
            ) : <p className="text-sm text-fg-muted">{d.data.retention_note}</p>}
          </div>
          <p className="text-xs text-fg-muted lg:col-span-2">
            Origem: {d.data.source} · consultado em {formatDateTime(d.data.fetched_at)} ·{" "}
            <a href={d.data.video.url} target="_blank" rel="noreferrer" className="underline">abrir no YouTube <ExternalLink className="inline size-3" /></a>
          </p>
        </div>
      )}
    </Panel>
  );
}

function Report({ r, q }: { r: AnalyticsReport; q: AnalyticsQuery }) {
  const [video, setVideo] = React.useState<string | null>(null);
  const [table, setTable] = React.useState(false);
  const ch = r.channel!;
  const s = r.summary as AnalyticsTotals;
  const p = r.previous ?? undefined;
  const series = r.series ?? [];
  const pubs = r.publications;
  const revenue = r.unavailable?.find((u) => u.metric === "estimated_revenue");
  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label="Visualizações" value={formatNumber(s.views)}><Delta cur={s.views} prev={p?.views} /></Tile>
        <Tile label="Tempo de exibição (horas)" value={hours(s.minutes_watched)}><Delta cur={s.minutes_watched} prev={p?.minutes_watched} /></Tile>
        <Tile label="Duração média de visualização" value={dur(s.average_view_duration)} sub="tempo de exibição ÷ visualizações" />
        <Tile label="Variação de inscritos" value={`${s.subscribers_net >= 0 ? "+" : ""}${formatNumber(s.subscribers_net)}`}
          sub={`+${formatNumber(s.subscribers_gained)} ganhos · −${formatNumber(s.subscribers_lost)} perdidos`} />
        <Tile label="Inscritos (total)" value={ch.subscriber_count == null ? "Indisponível" : formatNumber(ch.subscriber_count)}
          sub={ch.hidden_subscriber_count ? "O canal oculta o total" : `dado público · ${ch.public_synced_at ? formatDateTime(ch.public_synced_at) : "—"}`} />
        <Tile label="Vídeos publicados (total)" value={ch.video_count == null ? "—" : formatNumber(ch.video_count)} sub={`${pubs?.clipia_total ?? 0} enviados pela CLIPIA`} />
        <Tile label="Receita estimada" value={s.estimated_revenue == null ? "Indisponível" : usd(s.estimated_revenue)}
          sub={s.estimated_revenue == null ? revenue?.reason : "valor do YouTube Analytics (USD)"}>
          {s.estimated_revenue == null && !ch.revenue_authorized && <div className="mt-2"><Authorize channelId={ch.id} revenue label="Autorizar receita" /></div>}
        </Tile>
      </div>

      <Panel title="Evolução das visualizações" note={r.lag_note}>
        <LineChart points={series.map((d) => ({ key: d.day, label: day(d.day), value: d.views }))} format={formatNumber} yLabel="Visualizações por dia" />
        <button type="button" className="mt-3 text-xs text-brand-light underline" onClick={() => setTable(!table)}>{table ? "Ocultar tabela" : "Ver dados em tabela"}</button>
        {table && (
          <div className="mt-2 max-h-64 overflow-auto rounded-lg border border-line">
            <table className="w-full min-w-[420px] text-xs">
              <thead className="sticky top-0 bg-bg2 text-fg-muted"><tr><th className="p-2 text-left">Dia</th><th className="p-2 text-right">Visualizações</th><th className="p-2 text-right">Minutos</th><th className="p-2 text-right">Inscritos +</th><th className="p-2 text-right">Inscritos −</th></tr></thead>
              <tbody>{series.map((d) => (
                <tr key={d.day} className="border-t border-line"><td className="p-2">{formatDate(d.day)}</td>
                  {[d.views, d.minutes_watched, d.subscribers_gained, d.subscribers_lost].map((v, i) => <td key={i} className="p-2 text-right tabular-nums">{v == null ? "sem dados" : formatNumber(v)}</td>)}</tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Panel>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Evolução de inscritos">
          <DivergingBars items={series.map((d) => ({ key: d.day, label: day(d.day), up: d.subscribers_gained, down: d.subscribers_lost }))} />
        </Panel>
        <Panel title={`Desempenho por ${r.bucket_mode === "month" ? "mês" : "semana"}`} note="Visualizações somadas em cada intervalo.">
          <Bars items={(r.buckets ?? []).map((b) => ({ key: b.key, label: r.bucket_mode === "month" ? month(b.key) : day(b.key), value: b.views }))} format={formatNumber} />
        </Panel>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Comparação de vídeos (visualizações no período)" note={r.videos_note ?? "Clique em um vídeo para ver a evolução diária e a retenção."}>
          {r.videos?.length ? (
            <HBars items={r.videos.slice(0, 10).map((v) => ({ key: v.youtube_video_id, label: v.title || v.youtube_video_id, value: v.views ?? 0 }))}
              format={formatNumber} selected={video} onSelect={setVideo} />
          ) : <p className="text-sm text-fg-muted">{r.videos_note ? "" : "Nenhum vídeo com visualizações no período."}</p>}
        </Panel>
        <Panel title="Histórico de publicações (12 meses)"
          note={pubs?.catalog_available ? `Catálogo público do canal (${pubs.catalog_size} envios mais recentes) e envios feitos pela CLIPIA.` : "Catálogo do canal ainda não sincronizado: exibindo apenas envios feitos pela CLIPIA."}>
          <Bars items={(pubs?.months ?? []).map((m) => ({ key: m.month, label: month(m.month), value: m.total, part: m.clipia }))}
            format={(v) => String(Math.round(v))} totalLabel="Todos os envios" partLabel="Pela CLIPIA" />
        </Panel>
      </div>

      {video && <VideoDetail videoId={video} q={{ ...q, channel_id: ch.id }} onClose={() => setVideo(null)} />}

      {r.videos && r.videos.length > 0 && (
        <Panel title="Desempenho por vídeo">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-xs">
              <thead className="text-fg-muted"><tr className="text-left">
                <th className="p-2">Vídeo</th><th className="p-2 text-right">Visualizações</th><th className="p-2 text-right">Horas</th><th className="p-2 text-right">Duração média</th>
                <th className="p-2 text-right">% assistida</th><th className="p-2 text-right">Curtidas</th><th className="p-2 text-right">Comentários</th><th className="p-2 text-right">Inscritos +</th></tr></thead>
              <tbody>{r.videos.map((v) => (
                <tr key={v.youtube_video_id} className={cn("cursor-pointer border-t border-line hover:bg-bg2", video === v.youtube_video_id && "bg-bg2")} onClick={() => setVideo(v.youtube_video_id)}>
                  <td className="max-w-[260px] truncate p-2">{v.title || v.youtube_video_id}</td>
                  <td className="p-2 text-right tabular-nums">{v.views == null ? "—" : formatNumber(v.views)}</td>
                  <td className="p-2 text-right tabular-nums">{v.minutes_watched == null ? "—" : hours(v.minutes_watched)}</td>
                  <td className="p-2 text-right tabular-nums">{dur(v.average_view_duration)}</td>
                  <td className="p-2 text-right tabular-nums">{v.average_view_percentage == null ? "—" : `${v.average_view_percentage.toFixed(1)}%`}</td>
                  <td className="p-2 text-right tabular-nums">{v.likes ?? "—"}</td>
                  <td className="p-2 text-right tabular-nums">{v.comments ?? "—"}</td>
                  <td className="p-2 text-right tabular-nums">{v.subscribers_gained ?? "—"}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        </Panel>
      )}
      <Sources r={r} />
    </div>
  );
}

function Sources({ r }: { r: AnalyticsReport }) {
  const ch = r.channel;
  return (
    <section className="rounded-2xl border border-line bg-card p-5 text-xs text-fg-muted">
      <h2 className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-fg"><Info className="size-4" />Origem dos dados</h2>
      <ul className="space-y-1">
        <li>Métricas por período e por vídeo: {r.sources.analytics}{ch?.analytics_synced_at && <> · atualizado em {formatDateTime(ch.analytics_synced_at)}</>}</li>
        <li>Inscritos totais, vídeos e catálogo: {r.sources.data}{ch?.public_synced_at && <> · atualizado em {formatDateTime(ch.public_synced_at)}</>}</li>
        <li>Envios pela CLIPIA: {r.sources.clipia}</li>
      </ul>
      {!!r.unavailable?.length && (
        <>
          <h3 className="mb-1 mt-3 font-semibold text-fg">Métricas indisponíveis</h3>
          <ul className="list-disc space-y-0.5 pl-4">{r.unavailable.map((u) => <li key={u.metric}>{u.reason}</li>)}</ul>
        </>
      )}
    </section>
  );
}

function Page() {
  const params = useSearchParams();
  const router = useRouter();
  const handled = React.useRef(false);
  const [channel, setChannel] = React.useState<string | undefined>(undefined);
  const [period, setPeriod] = React.useState("28");
  const [range, setRange] = React.useState({ start: "", end: "" });
  const q: AnalyticsQuery = period === "custom" ? { channel_id: channel, period, start: range.start, end: range.end } : { channel_id: channel, period };
  const customReady = period !== "custom" || (range.start && range.end);
  const rep = useAnalytics(customReady ? q : { channel_id: channel, period: "28" });
  const sync = useSyncAnalytics();

  React.useEffect(() => {
    if (handled.current) return;
    const ok = params.get("conectado");
    const err = params.get("erro");
    if (!ok && !err) return;
    handled.current = true;
    if (ok) toast.success("Acesso ao YouTube Analytics autorizado. Sincronize o canal para carregar as métricas.");
    else toast.error("Não foi possível autorizar", OAUTH_ERRORS[err ?? ""] ?? OAUTH_ERRORS.google);
    router.replace("/app/youtube/analytics");
  }, [params, router]);

  const r = rep.data;
  const ch = r?.channel;
  const doSync = () => ch && sync.mutate(ch.id, {
    onSuccess: (s) => (s.analytics_status === "ok" ? toast.success("Métricas sincronizadas.") : toast.warning("Sincronização incompleta", s.analytics_error ?? undefined)),
    onError: (e) => toast.error("Não foi possível sincronizar", errorMessage(e)),
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h1 className="text-2xl font-bold">Analytics</h1>
          <p className="mt-1 text-sm text-fg-muted">Desempenho dos seus canais com dados oficiais do YouTube. Nenhum número é estimado pela CLIPIA.</p>
        </div>
        {r && r.channels.length > 0 && (
          <div className="flex flex-wrap items-end gap-2">
            <div className="space-y-1"><Label>Canal</Label>
              <NativeSelect value={ch?.id ?? ""} onChange={(e) => setChannel(e.target.value)}>
                {r.channels.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
              </NativeSelect></div>
            {ch?.analytics_authorized && <Button variant="outline" loading={sync.isPending} disabled={!r.google.available} onClick={doSync}><RefreshCw className="size-4" />Sincronizar</Button>}
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-end gap-2">
        {PERIODS.map(([k, l]) => (
          <button key={k} type="button" onClick={() => setPeriod(k)}
            className={cn("rounded-full border px-3 py-1.5 text-sm", period === k ? "border-brand bg-brand/15 text-brand-light" : "border-line text-fg-muted hover:text-fg")}>{l}</button>
        ))}
        {period === "custom" && (
          <div className="flex items-end gap-2">
            <div className="space-y-1"><Label htmlFor="ini">De</Label><Input id="ini" type="date" value={range.start} onChange={(e) => setRange({ ...range, start: e.target.value })} /></div>
            <div className="space-y-1"><Label htmlFor="fim">Até</Label><Input id="fim" type="date" value={range.end} onChange={(e) => setRange({ ...range, end: e.target.value })} /></div>
          </div>
        )}
      </div>
      {period === "custom" && !customReady && <p className="text-xs text-fg-muted">Escolha as duas datas para aplicar o período personalizado.</p>}

      {rep.error ? <ErrorAlert error={rep.error} /> : !r ? <Skeleton className="h-96 rounded-2xl" /> : (
        <>
          {!r.google.available && r.state !== "no_channel" && <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 text-sm">{r.google.message}</div>}
          {ch?.analytics_error && (
            <div className="flex gap-2 rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-sm">
              <AlertTriangle className="mt-0.5 size-4 shrink-0 text-red-300" />
              <span>Erro de sincronização: {ch.analytics_error}{ch.analytics_status === "token_expired" && <> <Link href="/app/youtube/canais" className="underline">Reconectar canal</Link></>}</span>
            </div>
          )}
          {r.state === "no_channel" && (
            <div className="rounded-2xl border border-dashed border-line p-10 text-center">
              <Tv className="mx-auto size-8 text-fg-muted" />
              <p className="mt-3 font-medium">Conecte um canal para ver o Analytics</p>
              <p className="mt-1 text-sm text-fg-muted">Depois de conectar e autorizar o acesso às métricas, aguarde a primeira sincronização.</p>
              <Button className="mt-4" asChild><Link href="/app/youtube/canais">Ir para Meus Canais</Link></Button>
            </div>
          )}
          {r.state === "not_authorized" && ch && (
            <div className="rounded-2xl border border-line bg-card p-6">
              <BarChart3 className="size-7 text-brand-light" />
              <p className="mt-3 font-medium">Autorize o acesso ao YouTube Analytics de {ch.title}</p>
              <p className="mt-1 max-w-2xl text-sm text-fg-muted">Visualizações por dia, tempo de exibição, inscritos ganhos e perdidos e retenção são dados privados do canal. O YouTube só os libera com a sua autorização, feita na página oficial do Google (a CLIPIA nunca pede sua senha). O acesso é somente leitura.</p>
              <div className="mt-4 flex flex-wrap gap-2"><Authorize channelId={ch.id} label="Autorizar Analytics" /><Authorize channelId={ch.id} revenue label="Autorizar Analytics e receita" /></div>
              {ch.subscriber_count != null && <p className="mt-4 text-xs text-fg-muted">Dados públicos já disponíveis: {formatNumber(ch.subscriber_count)} inscritos · {formatNumber(ch.video_count ?? 0)} vídeos.</p>}
            </div>
          )}
          {r.state === "waiting_sync" && ch && (
            <div className="rounded-2xl border border-dashed border-line p-10 text-center">
              <RefreshCw className="mx-auto size-7 text-fg-muted" />
              <p className="mt-3 font-medium">Aguardando a primeira sincronização</p>
              <p className="mt-1 text-sm text-fg-muted">A sincronização automática acontece periodicamente. Você também pode sincronizar agora.</p>
              <Button className="mt-4" loading={sync.isPending} disabled={!r.google.available} onClick={doSync}><RefreshCw className="size-4" />Sincronizar agora</Button>
            </div>
          )}
          {r.state === "ok" && r.summary && <Report r={r} q={q} />}
          {r.state !== "ok" && r.state !== "no_channel" && <Sources r={r} />}
        </>
      )}
    </div>
  );
}

export default function AnalyticsPage() {
  return <React.Suspense fallback={<Skeleton className="h-96 rounded-2xl" />}><Page /></React.Suspense>;
}
