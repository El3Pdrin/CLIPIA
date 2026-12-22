"use client";
import { AccessDenied, ErrorAlert } from "@/components/api-error";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api";
import { formatBRL, formatNumber } from "@/lib/format";

export function AdminQueryState({ isLoading, error }: { isLoading: boolean; error: unknown }) {
  if (isLoading) return <Skeleton className="h-64 w-full" />;
  if (error instanceof ApiError && error.status === 403) return <AccessDenied />;
  if (error) return <ErrorAlert error={error} />;
  return null;
}

export function MetricCard({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <Card className="p-5">
      <p className="text-[13px] text-fg-muted">{label}</p>
      <p className="mt-2 text-[26px] font-semibold leading-tight tracking-[-0.025em] tabular-nums [overflow-wrap:anywhere]">{value}</p>
      {hint && <p className="mt-1 text-xs text-fg-muted">{hint}</p>}
    </Card>
  );
}

const LABELS: Record<string, string> = {
  users_total: "Usuários",
  users_blocked: "Usuários bloqueados",
  users_new_30d: "Novos usuários (30d)",
  revenue_cents_30d: "Receita (30d)",
  payments_pending: "Pagamentos pendentes",
  technical_failures_30d: "Falhas técnicas (30d)",
  credits_in_circulation: "Créditos em circulação",
  credits_reserved: "Créditos reservados",
  provider_cost_cents_30d: "Custo de provedores (30d)",
  revenue_cents: "Receita aprovada",
  refunded_cents: "Estornos",
  test_revenue_cents: "Receita de teste",
  credits_issued: "Créditos emitidos",
  credits_consumed: "Créditos consumidos",
  credits_refunded: "Créditos reembolsados",
  jobs_by_status: "Jobs por status",
  providers: "Provedores",
};

export function labelFor(key: string) {
  return LABELS[key] ?? key.replace(/_/g, " ");
}

export function formatMetric(key: string, v: unknown): string {
  if (typeof v === "number") return key.endsWith("_cents") || key.includes("_cents_") ? formatBRL(v) : formatNumber(v);
  if (v == null) return "—";
  return String(v);
}

/** Renderiza métricas escalares como cards e objetos aninhados como listas. */
export function MetricsGrid({ data, skip = [] }: { data: Record<string, unknown>; skip?: string[] }) {
  const scalars = Object.entries(data).filter(([k, v]) => !skip.includes(k) && (typeof v !== "object" || v === null));
  const nested = Object.entries(data).filter(([k, v]) => !skip.includes(k) && v && typeof v === "object" && !Array.isArray(v));
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
        {scalars.map(([k, v]) => (
          <MetricCard key={k} label={labelFor(k)} value={formatMetric(k, v)} />
        ))}
      </div>
      {nested.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2">
          {nested.map(([k, v]) => (
            <Card key={k} className="min-w-0 p-5">
              <p className="mb-3 text-sm font-medium">{labelFor(k)}</p>
              <dl className="space-y-1 text-sm">
                {Object.entries(v as Record<string, unknown>).map(([ik, iv]) => (
                  <div key={ik} className="flex justify-between gap-3 border-b border-line/50 py-1 last:border-0">
                    <dt className="text-fg-muted">{ik}</dt>
                    <dd className="min-w-0 text-right [overflow-wrap:anywhere]">{typeof iv === "object" && iv !== null ? Object.entries(iv).map(([a, b]) => `${a}: ${String(b)}`).join(" · ") : formatMetric(k, iv)}</dd>
                  </div>
                ))}
              </dl>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

export function Table({ head, children }: { head: string[]; children: React.ReactNode }) {
  return (
    <Card className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-fg-muted">
          <tr className="border-b border-line">
            {head.map((h, i) => (
              <th key={i} className="whitespace-nowrap p-3 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="[&>tr]:border-b [&>tr]:border-line/60 [&>tr:last-child]:border-0 [&_td]:p-3">{children}</tbody>
      </table>
    </Card>
  );
}
