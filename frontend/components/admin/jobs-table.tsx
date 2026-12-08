"use client";
import Link from "next/link";
import { Badge } from "@/components/ui/badge";
import { JobStatusBadge, RefundBadge } from "@/components/status-badge";
import { Table } from "./admin-ui";
import { JOB_TYPE_LABEL } from "@/lib/constants";
import { formatDateTime, formatNumber } from "@/lib/format";
import type { AdminJob } from "@/lib/types";

export function AdminJobsTable({ jobs }: { jobs: AdminJob[] }) {
  return (
    <Table head={["Data", "Tipo", "Status", "Falha", "Custo", "Reembolso"]}>
      {jobs.map((j) => (
        <tr key={j.id}>
          <td className="whitespace-nowrap text-fg-muted">{formatDateTime(j.created_at)}</td>
          <td>
            <Link href={`/admin/jobs/${j.id}`} className="font-medium hover:text-brand-light">
              {JOB_TYPE_LABEL[j.type] ?? j.type}
            </Link>
            {j.is_mock && (
              <Badge variant="secondary" className="ml-2">
                mock
              </Badge>
            )}
            {j.error_message && <p className="mt-1 max-w-xs truncate text-xs text-red-300">{j.error_message}</p>}
          </td>
          <td>
            <JobStatusBadge status={j.status} />
          </td>
          <td className="text-fg-muted">{j.failure_kind === "technical" ? "Técnica" : j.failure_kind === "user" ? "Usuário" : "—"}</td>
          <td>{formatNumber(j.cost_credits)}</td>
          <td>
            <RefundBadge status={j.refund_status} />
          </td>
        </tr>
      ))}
    </Table>
  );
}
