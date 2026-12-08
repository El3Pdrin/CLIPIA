"use client";
import { PageHeader } from "@/components/page-header";
import { AdminQueryState, MetricsGrid } from "@/components/admin/admin-ui";
import { useAdminDashboard } from "@/hooks/use-admin";

export default function AdminDashboardPage() {
  const q = useAdminDashboard();
  return (
    <div>
      <PageHeader title="Dashboard" description="Métricas gerais da plataforma." />
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {q.data && <MetricsGrid data={q.data} />}
    </div>
  );
}
