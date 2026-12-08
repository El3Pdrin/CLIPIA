"use client";
import * as React from "react";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { AdminQueryState, Table } from "@/components/admin/admin-ui";
import { toItems, useAdminList } from "@/hooks/use-admin";
import { formatDateTime } from "@/lib/format";
import type { Audit } from "@/lib/types";

const PAGE = 50;

export default function AdminAuditPage() {
  const [offset, setOffset] = React.useState(0);
  const q = useAdminList<Audit>("/admin/audit-logs", { limit: PAGE, offset });
  const items = toItems(q.data);
  const total = q.data && !Array.isArray(q.data) ? q.data.total : items.length;
  return (
    <div>
      <PageHeader title="Auditoria" description="Todas as ações administrativas registradas." />
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {q.data && (
        <>
          <Table head={["Data", "Ação", "Alvo", "Motivo", "Ator", "IP"]}>
            {items.map((a) => (
              <tr key={a.id}>
                <td className="whitespace-nowrap text-fg-muted">{formatDateTime(a.created_at)}</td>
                <td className="font-medium">{a.action}</td>
                <td className="text-fg-muted">
                  {a.target_type}
                  {a.target_id ? ` · ${a.target_id.slice(0, 8)}` : ""}
                </td>
                <td className="max-w-xs truncate text-fg-muted" title={a.reason ?? undefined}>
                  {a.reason ?? "—"}
                </td>
                <td className="text-fg-muted">{a.actor_id ? a.actor_id.slice(0, 8) : "sistema"}</td>
                <td className="text-fg-muted">{a.ip ?? "—"}</td>
              </tr>
            ))}
          </Table>
          <div className="mt-4 flex items-center justify-end gap-2 text-sm">
            <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
              Anterior
            </Button>
            <Button variant="outline" size="sm" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>
              Próxima
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
