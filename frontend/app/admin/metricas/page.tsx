"use client";
import * as React from "react";
import { PageHeader } from "@/components/page-header";
import { Card } from "@/components/ui/card";
import { AdminQueryState, MetricCard } from "@/components/admin/admin-ui";
import { useAdminMetrics, type AdminMetrics } from "@/hooks/use-admin";
import { formatBRL, formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

const SERIES: { key: keyof AdminMetrics["series"]; title: string; money?: boolean }[] = [
  { key: "revenue_cents", title: "Receita aprovada", money: true },
  { key: "signups", title: "Novos usuários" },
  { key: "credits_consumed", title: "Créditos consumidos" },
  { key: "jobs", title: "Gerações iniciadas" },
  { key: "posts", title: "Publicações na comunidade" },
  { key: "chat_messages", title: "Mensagens no bate-papo" },
];
const RANGES = [7, 30, 90];

const fmtDay = (iso: string) => {
  const [, m, d] = iso.split("-");
  return `${d}/${m}`;
};

export default function MetricsPage() {
  const [days, setDays] = React.useState(30);
  const [table, setTable] = React.useState(false);
  const q = useAdminMetrics(days);
  const t = q.data?.totals;
  return (
    <div>
      <PageHeader
        title="Métricas"
        description="Evolução diária da plataforma. Valores de teste não entram em receita."
        actions={
          <div className="flex items-center gap-2">
            <div className="flex rounded-xl border border-line bg-card p-0.5" role="group" aria-label="Período">
              {RANGES.map((r) => (
                <button
                  key={r}
                  type="button"
                  aria-pressed={days === r}
                  onClick={() => setDays(r)}
                  className={cn("rounded-lg px-3 py-1 text-sm", days === r ? "bg-brand/25 text-fg" : "text-fg-muted hover:text-fg")}
                >
                  {r} dias
                </button>
              ))}
            </div>
            <button type="button" className="text-sm text-brand-light hover:underline" onClick={() => setTable((v) => !v)}>
              {table ? "Ver gráficos" : "Ver tabela"}
            </button>
          </div>
        }
      />
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {t && (
        <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <MetricCard label="Receita recorrente mensal" value={formatBRL(t.mrr_cents)} hint={`${formatNumber(t.subscriptions_active)} assinaturas ativas`} />
          <MetricCard
            label={`Consumo por ferramenta (${days}d)`}
            value={`${formatNumber(t.credits_consumed_by_tool.clipes)} / ${formatNumber(t.credits_consumed_by_tool.video_3d)}`}
            hint="Clipes / Vídeo 3D, em créditos"
          />
          <MetricCard
            label="Comunidade"
            value={formatNumber(t.posts_active)}
            hint={`publicações ativas · ${formatNumber(t.comments_period)} comentários no período · ${formatNumber(t.reports_open)} denúncias abertas`}
          />
        </div>
      )}
      {q.data &&
        (table ? (
          <SeriesTable data={q.data} />
        ) : (
          <div className="grid gap-4 lg:grid-cols-2">
            {SERIES.map((s) => (
              <BarChart key={s.key} title={s.title} days={q.data.days} values={q.data.series[s.key]} money={s.money} />
            ))}
          </div>
        ))}
    </div>
  );
}

function BarChart({ title, days, values, money }: { title: string; days: string[]; values: number[]; money?: boolean }) {
  const [hover, setHover] = React.useState<number | null>(null);
  const max = Math.max(...values, 0);
  const total = values.reduce((a, b) => a + b, 0);
  const fmt = (v: number) => (money ? formatBRL(v) : formatNumber(v));
  const ticks = [max, Math.round(max / 2)].filter((v, i, a) => v > 0 && a.indexOf(v) === i);
  const active = hover ?? values.length - 1;
  return (
    <Card className="p-5">
      <div className="mb-4 flex items-baseline justify-between gap-3">
        <p className="text-sm font-medium">{title}</p>
        <p className="text-right text-xs text-fg-muted">
          <span className="block text-base font-semibold text-fg">{fmt(total)}</span>
          no período
        </p>
      </div>
      <div className="relative h-40 pl-12">
        {ticks.map((v) => (
          <div key={v} className="absolute inset-x-0 border-t border-line/50" style={{ bottom: `${(v / max) * 100}%` }}>
            <span className="absolute -top-2 left-0 w-11 truncate text-right text-[10px] text-fg-muted">{fmt(v)}</span>
          </div>
        ))}
        <div className="absolute inset-x-0 bottom-0 border-t border-line" />
        <div className="relative flex h-full items-end gap-[2px]" onMouseLeave={() => setHover(null)}>
          {values.map((v, i) => (
            <button
              key={days[i]}
              type="button"
              aria-label={`${fmtDay(days[i])}: ${fmt(v)}`}
              className="group relative flex h-full flex-1 items-end focus:outline-none"
              onMouseEnter={() => setHover(i)}
              onFocus={() => setHover(i)}
            >
              <span
                className={cn("block w-full rounded-t-[4px] bg-brand transition-opacity", hover !== null && hover !== i && "opacity-50")}
                style={{ height: max ? `${Math.max((v / max) * 100, v > 0 ? 2 : 0)}%` : 0 }}
              />
            </button>
          ))}
        </div>
      </div>
      <div className="mt-2 flex justify-between pl-12 text-[10px] text-fg-muted">
        <span>{fmtDay(days[0])}</span>
        <span className="text-xs text-fg" aria-live="polite">
          {fmtDay(days[active])}: <strong>{fmt(values[active] ?? 0)}</strong>
        </span>
        <span>{fmtDay(days[days.length - 1])}</span>
      </div>
    </Card>
  );
}

function SeriesTable({ data }: { data: AdminMetrics }) {
  return (
    <Card className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-fg-muted">
          <tr className="border-b border-line">
            <th className="p-3 font-medium">Dia</th>
            {SERIES.map((s) => (
              <th key={s.key} className="p-3 text-right font-medium">{s.title}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.days.map((d, i) => (
            <tr key={d} className="border-b border-line/60 last:border-0">
              <td className="whitespace-nowrap p-3 text-fg-muted">{fmtDay(d)}</td>
              {SERIES.map((s) => (
                <td key={s.key} className="p-3 text-right">
                  {s.money ? formatBRL(data.series[s.key][i]) : formatNumber(data.series[s.key][i])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
