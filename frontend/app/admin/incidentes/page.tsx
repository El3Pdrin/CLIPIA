"use client";
import { ShieldCheck } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { EmptyState } from "@/components/empty-state";
import { AdminQueryState } from "@/components/admin/admin-ui";
import { AdminJobsTable } from "@/components/admin/jobs-table";
import { toItems, useAdminList } from "@/hooks/use-admin";
import type { AdminJob } from "@/lib/types";

export default function AdminIncidentsPage() {
  const q = useAdminList<AdminJob>("/admin/incidents");
  const items = toItems(q.data);
  return (
    <div>
      <PageHeader title="Incidentes" description="Jobs com falha técnica e status de reembolso." />
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {q.data && (items.length ? <AdminJobsTable jobs={items} /> : <EmptyState icon={ShieldCheck} title="Nenhum incidente" description="Nenhuma falha técnica registrada." />)}
    </div>
  );
}
