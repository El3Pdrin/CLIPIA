"use client";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { AdminQueryState, Table } from "@/components/admin/admin-ui";
import { toItems, useAdminList } from "@/hooks/use-admin";
import { JOB_TYPE_LABEL } from "@/lib/constants";
import { formatBRL, formatNumber } from "@/lib/format";

type CostRow = { type: string; is_mock: boolean; jobs: number; provider_cost_cents: number; credits_charged: number };

export default function AdminCostsPage() {
  const q = useAdminList<CostRow>("/admin/costs");
  return (
    <div>
      <PageHeader title="Custos" description="Custos estimados por provedor e tipo de job." />
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {q.data && (
        <Table head={["Tipo", "Jobs", "Custo do provedor", "Créditos cobrados"]}>
          {toItems(q.data).map((r, i) => (
            <tr key={i}>
              <td>
                {JOB_TYPE_LABEL[r.type] ?? r.type} {r.is_mock && <Badge variant="secondary">mock</Badge>}
              </td>
              <td>{formatNumber(r.jobs)}</td>
              <td>{formatBRL(r.provider_cost_cents)}</td>
              <td>{formatNumber(r.credits_charged)}</td>
            </tr>
          ))}
        </Table>
      )}
    </div>
  );
}
