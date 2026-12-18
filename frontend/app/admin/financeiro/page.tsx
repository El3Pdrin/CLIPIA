"use client";
import { PageHeader } from "@/components/page-header";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { AdminQueryState, MetricsGrid } from "@/components/admin/admin-ui";
import { BillingMonitorSection } from "@/components/admin/billing-monitor";
import { useAdminObject } from "@/hooks/use-admin";
import { formatBRL, formatNumber } from "@/lib/format";

interface Finance {
  mrr_cents: number;
  mrr_breakdown: { monthly_cents: number; annual_as_monthly_cents: number };
  annual_revenue_cents: number;
  subscription_revenue_cents: number;
  addon_revenue_cents: number;
  revenue_cents: number;
  refunded_cents: number;
  subscribers_by_plan: { plan_id: string; plan: string; billing_cycle: string; count: number }[];
  api_cost_cents: number;
  estimated_margin_percent: number | null;
  target_margin_percent: number;
  revenue_per_credit_cents: number;
  operations: {
    type: string;
    jobs: number;
    credits: number;
    provider_cost_cents: number;
    /** Parte do custo gasta em jobs que falharam e foram reembolsados. */
    failed_cost_cents: number;
    revenue_equiv_cents: number;
    margin_percent: number | null;
    below_target: boolean;
    status: "ok" | "pending";
  }[];
  credits_granted: Record<string, number>;
  credits_consumed: number;
  credits_refunded: number;
  credits_expired: number;
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card className="p-5">
      <p className="text-sm text-fg-muted">{label}</p>
      <p className="mt-1 text-2xl font-bold">{value}</p>
      {hint && <p className="mt-1 text-xs text-fg-muted">{hint}</p>}
    </Card>
  );
}

export default function AdminFinancePage() {
  const q = useAdminObject("/admin/finance");
  const f = q.data as unknown as Finance | undefined;
  return (
    <div>
      <PageHeader title="Financeiro" description="Receita real (sem pagamentos de teste), assinaturas, custos de API, margem e movimentação de créditos." />
      <div className="mb-8">
        <BillingMonitorSection />
      </div>
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {f && (
        <div className="space-y-8">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat label="MRR" value={formatBRL(f.mrr_cents)} hint={`Mensais ${formatBRL(f.mrr_breakdown.monthly_cents)} + anuais/12 ${formatBRL(f.mrr_breakdown.annual_as_monthly_cents)}`} />
            <Stat label="Receita de planos anuais" value={formatBRL(f.annual_revenue_cents)} />
            <Stat label="Receita de pacotes adicionais" value={formatBRL(f.addon_revenue_cents)} />
            <Stat label="Receita total aprovada" value={formatBRL(f.revenue_cents)} hint={`Estornado: ${formatBRL(f.refunded_cents)}`} />
            <Stat label="Custo de APIs (jobs reais)" value={formatBRL(f.api_cost_cents)} />
            <Stat
              label="Margem estimada"
              value={f.estimated_margin_percent === null ? "Pendente" : `${f.estimated_margin_percent}%`}
              hint={`Meta: ${f.target_margin_percent}%${f.estimated_margin_percent === null ? " · faltam custos reais dos provedores" : ""}`}
            />
            <Stat label="Receita por crédito (base)" value={`${f.revenue_per_credit_cents.toFixed(2).replace(".", ",")}¢`} />
            <Stat
              label="Créditos"
              value={formatNumber(f.credits_consumed)}
              hint={`consumidos · ${formatNumber(f.credits_refunded)} reembolsados · ${formatNumber(f.credits_expired)} expirados`}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card className="p-5">
              <p className="mb-3 text-sm font-medium">Assinantes por plano</p>
              {f.subscribers_by_plan.length ? (
                <ul className="space-y-1 text-sm">
                  {f.subscribers_by_plan.map((s) => (
                    <li key={`${s.plan_id}-${s.billing_cycle}`} className="flex justify-between border-b border-line/50 py-1 last:border-0">
                      <span className="text-fg-muted">
                        {s.plan} · {s.billing_cycle === "annual" ? "anual" : "mensal"}
                      </span>
                      <span>{formatNumber(s.count)}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-fg-muted">Nenhum assinante real ainda.</p>
              )}
            </Card>
            <Card className="p-5">
              <p className="mb-3 text-sm font-medium">Créditos concedidos por origem</p>
              <ul className="space-y-1 text-sm">
                {Object.entries(f.credits_granted).map(([k, v]) => (
                  <li key={k} className="flex justify-between border-b border-line/50 py-1 last:border-0">
                    <span className="text-fg-muted">{{ subscription: "Assinaturas", addon: "Pacotes adicionais", welcome: "Boas-vindas", admin: "Ajustes admin" }[k] ?? k}</span>
                    <span>{formatNumber(v)}</span>
                  </li>
                ))}
              </ul>
            </Card>
          </div>

          <Card className="overflow-x-auto">
            <p className="p-5 pb-0 text-sm font-medium">Custo e margem por operação (jobs reais concluídos)</p>
            {f.operations.length ? (
              <table className="mt-3 w-full text-sm">
                <thead className="text-left text-xs text-fg-muted">
                  <tr className="border-b border-line">
                    <th className="p-3 font-medium">Operação</th>
                    <th className="p-3 text-right font-medium">Jobs</th>
                    <th className="p-3 text-right font-medium">Créditos</th>
                    <th className="p-3 text-right font-medium">Custo API</th>
                    <th className="p-3 text-right font-medium">Perdido em falhas</th>
                    <th className="p-3 text-right font-medium">Receita equiv.</th>
                    <th className="p-3 text-right font-medium">Margem</th>
                  </tr>
                </thead>
                <tbody>
                  {f.operations.map((o) => (
                    <tr key={o.type} className="border-b border-line/60 last:border-0">
                      <td className="p-3">{o.type}</td>
                      <td className="p-3 text-right">{formatNumber(o.jobs)}</td>
                      <td className="p-3 text-right">{formatNumber(o.credits)}</td>
                      <td className="p-3 text-right">{formatBRL(o.provider_cost_cents)}</td>
                      <td className="p-3 text-right">{formatBRL(o.failed_cost_cents ?? 0)}</td>
                      <td className="p-3 text-right">{formatBRL(o.revenue_equiv_cents)}</td>
                      <td className="p-3 text-right">
                        {o.margin_percent === null ? (
                          <Badge variant="secondary">pendente</Badge>
                        ) : (
                          <Badge variant={o.below_target ? "destructive" : "success"}>{o.margin_percent}%</Badge>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="p-5 text-sm text-fg-muted">Ainda não há jobs reais concluídos com custo de provedor registrado.</p>
            )}
          </Card>

          <details className="text-sm">
            <summary className="cursor-pointer text-fg-muted">Dados brutos</summary>
            <div className="mt-4">
              <MetricsGrid data={q.data as Record<string, unknown>} skip={["operations", "subscribers_by_plan", "revenue_sources", "mrr_breakdown", "credits_granted"]} />
            </div>
          </details>
        </div>
      )}
    </div>
  );
}
