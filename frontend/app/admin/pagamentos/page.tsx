"use client";
import * as React from "react";
import Link from "next/link";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { NativeSelect } from "@/components/ui/select";
import { PaymentStatusBadge } from "@/components/status-badge";
import { AdminQueryState, Table } from "@/components/admin/admin-ui";
import { ReconcileManualQueue } from "@/components/admin/reconcile-manual";
import { toItems, useAdminList } from "@/hooks/use-admin";
import { PAYMENT_STATUS_LABEL } from "@/lib/constants";
import { formatBRL, formatDateTime, formatNumber } from "@/lib/format";
import type { Payment } from "@/lib/types";

export default function AdminPaymentsPage() {
  const [status, setStatus] = React.useState("");
  const q = useAdminList<Payment & { user_id?: string }>("/admin/payments", { status: status || undefined });
  return (
    <div>
      <PageHeader title="Pagamentos" />
      <ReconcileManualQueue />
      <div className="mb-4 max-w-xs">
        <NativeSelect value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filtrar por status">
          <option value="">Todos os status</option>
          {Object.entries(PAYMENT_STATUS_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </NativeSelect>
      </div>
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {q.data && (
        <Table head={["Data", "Usuário", "Provedor", "Método", "Créditos", "Valor", "Status"]}>
          {toItems(q.data).map((p) => (
            <tr key={p.id}>
              <td className="whitespace-nowrap text-fg-muted">{formatDateTime(p.created_at)}</td>
              <td>
                {p.user_id ? (
                  <Link href={`/admin/usuarios/${p.user_id}`} className="text-brand-light hover:underline">
                    ver
                  </Link>
                ) : (
                  "—"
                )}
              </td>
              <td>
                {p.provider} {p.is_test && <Badge variant="warning">teste</Badge>}
              </td>
              <td>{p.method}</td>
              <td>{formatNumber(p.credits)}</td>
              <td>{formatBRL(p.amount_cents)}</td>
              <td>
                <PaymentStatusBadge status={p.status} />
              </td>
            </tr>
          ))}
        </Table>
      )}
    </div>
  );
}
