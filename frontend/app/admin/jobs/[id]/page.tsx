"use client";
import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, RotateCcw } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorAlert } from "@/components/api-error";
import { JsonViewer } from "@/components/json-viewer";
import { toast } from "@/components/ui/toast";
import { JobStatusBadge, RefundBadge } from "@/components/status-badge";
import { AdminQueryState, MetricCard } from "@/components/admin/admin-ui";
import { useAdminJob, useAdminRefund } from "@/hooks/use-admin";
import { JOB_TYPE_LABEL } from "@/lib/constants";
import { formatBRL, formatDateTime, formatNumber } from "@/lib/format";

export default function AdminJobDetailPage() {
  const { id } = useParams<{ id: string }>();
  const q = useAdminJob(id);
  const refund = useAdminRefund(id);
  const [open, setOpen] = React.useState(false);
  const [reason, setReason] = React.useState("");
  const j = q.data;
  const canRefund = j && j.status === "failed" && j.failure_kind === "technical" && !["refunded"].includes(j.refund_status);
  return (
    <div>
      <Link href="/admin/jobs" className="mb-4 inline-flex items-center gap-1 text-sm text-fg-muted hover:text-fg">
        <ArrowLeft className="size-4" /> Jobs
      </Link>
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {j && (
        <>
          <PageHeader
            title={JOB_TYPE_LABEL[j.type] ?? j.type}
            description={`ID ${j.id}`}
            actions={
              canRefund ? (
                <Button variant="secondary" onClick={() => setOpen(true)}>
                  <RotateCcw /> Reembolsar (falha técnica)
                </Button>
              ) : undefined
            }
          />
          <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <MetricCard label="Status" value={<JobStatusBadge status={j.status} />} hint={`Etapa: ${j.stage} · ${j.progress}%`} />
            <MetricCard label="Custo" value={formatNumber(j.cost_credits)} hint="créditos" />
            <MetricCard label="Reembolso" value={<RefundBadge status={j.refund_status} />} hint={j.failure_kind ? `Falha: ${j.failure_kind}` : undefined} />
            <MetricCard
              label="Custo do provedor"
              value={typeof j.provider_cost_cents === "number" ? formatBRL(j.provider_cost_cents) : "—"}
              hint={j.is_mock ? "mock" : undefined}
            />
          </div>
          <Card className="mb-6">
            <CardContent className="grid gap-2 pt-5 text-sm sm:grid-cols-2">
              <p>
                <span className="text-fg-muted">Usuário:</span>{" "}
                {j.user_id ? (
                  <Link className="text-brand-light hover:underline" href={`/admin/usuarios/${j.user_id}`}>
                    {String(j.user_id)}
                  </Link>
                ) : (
                  "—"
                )}
              </p>
              <p>
                <span className="text-fg-muted">Criado:</span> {formatDateTime(j.created_at)}
              </p>
              <p>
                <span className="text-fg-muted">Início:</span> {formatDateTime(j.started_at)}
              </p>
              <p>
                <span className="text-fg-muted">Fim:</span> {formatDateTime(j.finished_at)}
              </p>
              {j.error_message && (
                <p className="text-red-300 sm:col-span-2">
                  {j.error_code ? `[${j.error_code}] ` : ""}
                  {j.error_message}
                </p>
              )}
            </CardContent>
          </Card>
          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="min-w-0">
              <CardHeader>
                <CardTitle>Logs</CardTitle>
              </CardHeader>
              <CardContent>
                <JsonViewer data={j.logs ?? []} />
              </CardContent>
            </Card>
            <Card className="min-w-0">
              <CardHeader>
                <CardTitle>Parâmetros e resultado</CardTitle>
              </CardHeader>
              <CardContent>
                <JsonViewer data={{ params: j.params, result: j.result, reservation: j.reservation }} />
              </CardContent>
            </Card>
          </div>
          <ConfirmDialog
            open={open}
            onOpenChange={setOpen}
            title="Reembolsar job"
            description="Reembolso integral, permitido apenas para falhas técnicas comprovadas. A ação é idempotente e auditada."
            confirmLabel="Reembolsar"
            loading={refund.isPending}
            onConfirm={() => {
              if (reason.trim().length < 5) {
                toast.error("Informe um motivo com pelo menos 5 caracteres.");
                return;
              }
              refund.mutate(reason.trim(), {
                onSuccess: () => {
                  toast.success("Reembolso processado.");
                  setOpen(false);
                  q.refetch();
                },
              });
            }}
          >
            <div className="flex flex-col gap-2">
              <Label htmlFor="refund-reason">Motivo</Label>
              <Textarea id="refund-reason" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />
            </div>
            {refund.error && <ErrorAlert error={refund.error} className="mt-3" />}
          </ConfirmDialog>
        </>
      )}
    </div>
  );
}
