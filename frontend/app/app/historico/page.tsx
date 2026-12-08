"use client";
import Link from "next/link";
import { CreditCard, History } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { EmptyState } from "@/components/empty-state";
import { ErrorAlert } from "@/components/api-error";
import { JobStatusBadge, PaymentStatusBadge, RefundBadge } from "@/components/status-badge";
import { useJobs } from "@/hooks/use-projects";
import { usePayments } from "@/hooks/use-credits";
import { JOB_TYPE_LABEL, jobHref } from "@/lib/constants";
import { formatBRL, formatDateTime, formatNumber } from "@/lib/format";

export default function HistoryPage() {
  const jobs = useJobs(100);
  const payments = usePayments();
  return (
    <div>
      <PageHeader title="Histórico" description="Seus processamentos e pagamentos." />
      <Tabs defaultValue="jobs">
        <TabsList>
          <TabsTrigger value="jobs">Processamentos</TabsTrigger>
          <TabsTrigger value="payments">Pagamentos</TabsTrigger>
        </TabsList>
        <TabsContent value="jobs">
          {jobs.error && <ErrorAlert error={jobs.error} />}
          {jobs.isLoading ? (
            <Skeleton className="h-64" />
          ) : jobs.data?.items.length ? (
            <Card className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-fg-muted">
                  <tr className="border-b border-line">
                    <th className="p-4 font-medium">Data</th>
                    <th className="p-4 font-medium">Tipo</th>
                    <th className="p-4 font-medium">Status</th>
                    <th className="p-4 text-right font-medium">Custo</th>
                    <th className="p-4 font-medium">Reembolso</th>
                    <th className="p-4" />
                  </tr>
                </thead>
                <tbody>
                  {jobs.data.items.map((j) => (
                    <tr key={j.id} className="border-b border-line/60 last:border-0">
                      <td className="whitespace-nowrap p-4 text-fg-muted">{formatDateTime(j.created_at)}</td>
                      <td className="p-4">
                        {JOB_TYPE_LABEL[j.type] ?? j.type} {j.is_mock && <Badge variant="secondary">mock</Badge>}
                        {j.error_message && <p className="mt-1 text-xs text-red-300">{j.error_message}</p>}
                      </td>
                      <td className="p-4">
                        <JobStatusBadge status={j.status} />
                      </td>
                      <td className="p-4 text-right">{formatNumber(j.cost_credits)}</td>
                      <td className="p-4">
                        <RefundBadge status={j.refund_status} />
                      </td>
                      <td className="p-4 text-right">
                        {jobHref(j.type, j.project_id) && (
                          <Link href={jobHref(j.type, j.project_id)!} className="text-xs text-brand-light hover:underline">
                            Projeto
                          </Link>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          ) : (
            !jobs.error && <EmptyState icon={History} title="Nenhum processamento ainda" />
          )}
        </TabsContent>
        <TabsContent value="payments">
          {payments.error && <ErrorAlert error={payments.error} />}
          {payments.isLoading ? (
            <Skeleton className="h-64" />
          ) : payments.data?.length ? (
            <Card className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-fg-muted">
                  <tr className="border-b border-line">
                    <th className="p-4 font-medium">Data</th>
                    <th className="p-4 font-medium">Método</th>
                    <th className="p-4 text-right font-medium">Créditos</th>
                    <th className="p-4 text-right font-medium">Valor</th>
                    <th className="p-4 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {payments.data.map((p) => (
                    <tr key={p.id} className="border-b border-line/60 last:border-0">
                      <td className="whitespace-nowrap p-4 text-fg-muted">{formatDateTime(p.created_at)}</td>
                      <td className="p-4">
                        {p.method === "pix" ? "Pix" : "Cartão"} {p.is_test && <Badge variant="warning">teste</Badge>}
                      </td>
                      <td className="p-4 text-right">{formatNumber(p.credits)}</td>
                      <td className="p-4 text-right">{formatBRL(p.amount_cents)}</td>
                      <td className="p-4">
                        <PaymentStatusBadge status={p.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          ) : (
            !payments.error && <EmptyState icon={CreditCard} title="Nenhum pagamento ainda" />
          )}
        </TabsContent>
      </Tabs>
    </div>
  );
}
