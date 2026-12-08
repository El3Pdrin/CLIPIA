"use client";
import * as React from "react";
import Link from "next/link";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/select";
import { AdminQueryState, Table } from "@/components/admin/admin-ui";
import { EmptyState } from "@/components/empty-state";
import { toItems, useAdminList } from "@/hooks/use-admin";
import { formatDate, formatNumber } from "@/lib/format";
import type { Subscription } from "@/lib/types";
import { Repeat } from "lucide-react";

const STATUS: Record<Subscription["status"], { label: string; variant: "success" | "warning" | "destructive" | "secondary" }> = {
  active: { label: "Ativa", variant: "success" },
  pending: { label: "Aguardando", variant: "warning" },
  past_due: { label: "Pagamento pendente", variant: "destructive" },
  canceled: { label: "Cancelada", variant: "secondary" },
};
const PAGE = 50;

type Row = Subscription & { user: { id: string; email: string; name: string } };

export default function AdminSubscriptionsPage() {
  const [status, setStatus] = React.useState("");
  const [offset, setOffset] = React.useState(0);
  const q = useAdminList<Row>("/admin/subscriptions", { status: status || undefined, limit: PAGE, offset });
  const items = toItems(q.data);
  const total = q.data && !Array.isArray(q.data) ? q.data.total : items.length;
  return (
    <div>
      <PageHeader title="Assinaturas" description="Assinatura mensal única por usuário. O status vem sempre do provedor de pagamento." />
      <div className="mb-4 max-w-xs">
        <NativeSelect value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }} aria-label="Filtrar por status">
          <option value="">Todos os status</option>
          {Object.entries(STATUS).map(([k, v]) => (
            <option key={k} value={k}>{v.label}</option>
          ))}
        </NativeSelect>
      </div>
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {q.data && !items.length && <EmptyState icon={Repeat} title="Nenhuma assinatura" description="As assinaturas aparecerão aqui." />}
      {items.length > 0 && (
        <Table head={["Usuário", "Plano", "Status", "Créditos/mês", "Valor", "Período até", "Início"]}>
          {items.map((s) => (
            <tr key={s.id}>
              <td>
                <Link href={`/admin/usuarios/${s.user.id}`} className="text-brand-light hover:underline">{s.user.name}</Link>
                <span className="block text-xs text-fg-muted">{s.user.email}</span>
              </td>
              <td>
                {s.plan_name} {s.is_test && <Badge variant="warning">teste</Badge>}
              </td>
              <td>
                <Badge variant={STATUS[s.status].variant}>{s.cancel_at_period_end ? "Cancelamento agendado" : STATUS[s.status].label}</Badge>
              </td>
              <td>{formatNumber(s.monthly_credits)}</td>
              <td className="whitespace-nowrap">{s.price_label}</td>
              <td className="whitespace-nowrap text-fg-muted">{s.current_period_end ? formatDate(s.current_period_end) : "—"}</td>
              <td className="whitespace-nowrap text-fg-muted">{s.started_at ? formatDate(s.started_at) : "—"}</td>
            </tr>
          ))}
        </Table>
      )}
      {total > PAGE && (
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Anterior</Button>
          <Button variant="outline" size="sm" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Próxima</Button>
        </div>
      )}
    </div>
  );
}
