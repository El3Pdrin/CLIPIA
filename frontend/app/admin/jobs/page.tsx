"use client";
import * as React from "react";
import { PageHeader } from "@/components/page-header";
import { NativeSelect } from "@/components/ui/select";
import { AdminQueryState } from "@/components/admin/admin-ui";
import { AdminJobsTable } from "@/components/admin/jobs-table";
import { toItems, useAdminJobs } from "@/hooks/use-admin";
import { JOB_STATUS_LABEL } from "@/lib/constants";

export default function AdminJobsPage() {
  const [status, setStatus] = React.useState("");
  const q = useAdminJobs(status, 100);
  return (
    <div>
      <PageHeader title="Jobs" description="Processamentos de todos os usuários." />
      <div className="mb-4 max-w-xs">
        <NativeSelect value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Filtrar por status">
          <option value="">Todos os status</option>
          {Object.entries(JOB_STATUS_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </NativeSelect>
      </div>
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {q.data && <AdminJobsTable jobs={toItems(q.data)} />}
    </div>
  );
}
