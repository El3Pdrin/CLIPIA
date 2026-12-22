"use client";
import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Ban, CheckCircle2 } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { JobStatusBadge, PaymentStatusBadge } from "@/components/status-badge";
import { AdminQueryState, MetricCard, Table } from "@/components/admin/admin-ui";
import { CreditAdjustForm } from "@/components/admin/credit-adjust";
import { useAdminBlock, useAdminUser } from "@/hooks/use-admin";
import { JOB_TYPE_LABEL } from "@/lib/constants";
import { formatBRL, formatDateTime, formatNumber } from "@/lib/format";

export default function AdminUserDetailPage() {
  const { id } = useParams<{ id: string }>();
  const q = useAdminUser(id);
  const block = useAdminBlock(id);
  const [open, setOpen] = React.useState(false);
  const [reason, setReason] = React.useState("");
  const u = q.data?.user;
  return (
    <div>
      <Link href="/admin/usuarios" className="mb-4 inline-flex items-center gap-1 text-sm text-fg-muted hover:text-fg">
        <ArrowLeft className="size-4" /> Usuários
      </Link>
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {u && (
        <>
          <PageHeader
            title={u.profile?.name || u.email}
            description={u.email}
            actions={
              <Button variant={u.is_blocked ? "secondary" : "destructive"} onClick={() => setOpen(true)}>
                {u.is_blocked ? <CheckCircle2 /> : <Ban />} {u.is_blocked ? "Desbloquear" : "Bloquear"}
              </Button>
            }
          />
          <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <MetricCard label="Saldo" value={formatNumber(u.balance ?? 0)} />
            <MetricCard label="Reservado" value={formatNumber(u.reserved ?? 0)} />
            <MetricCard label="Papel" value={u.role} />
            <MetricCard
              label="Status"
              value={u.is_blocked ? <Badge variant="destructive">Bloqueado</Badge> : <Badge variant="success">Ativo</Badge>}
              hint={typeof q.data?.blocked_reason === "string" ? `Motivo: ${q.data.blocked_reason}` : undefined}
            />
          </div>
          <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
            <Tabs defaultValue="tx" className="min-w-0">
              <TabsList>
                <TabsTrigger value="tx">Transações</TabsTrigger>
                <TabsTrigger value="pay">Pagamentos</TabsTrigger>
                <TabsTrigger value="jobs">Jobs</TabsTrigger>
              </TabsList>
              <TabsContent value="tx">
                <Table head={["Data", "Tipo", "Descrição", "Valor", "Saldo"]}>
                  {(q.data?.transactions ?? []).map((t) => (
                    <tr key={t.id}>
                      <td className="whitespace-nowrap text-fg-muted">{formatDateTime(t.created_at)}</td>
                      <td>{t.type}</td>
                      <td className="text-fg-muted">{t.description}</td>
                      <td className={t.amount >= 0 ? "text-emerald-300" : "text-red-300"}>{formatNumber(t.amount)}</td>
                      <td>{formatNumber(t.balance_after)}</td>
                    </tr>
                  ))}
                </Table>
              </TabsContent>
              <TabsContent value="pay">
                <Table head={["Data", "Método", "Valor", "Status"]}>
                  {(q.data?.payments ?? []).map((p) => (
                    <tr key={p.id}>
                      <td className="whitespace-nowrap text-fg-muted">{formatDateTime(p.created_at)}</td>
                      <td>{p.method}</td>
                      <td>{formatBRL(p.amount_cents)}</td>
                      <td>
                        <PaymentStatusBadge status={p.status} />
                      </td>
                    </tr>
                  ))}
                </Table>
              </TabsContent>
              <TabsContent value="jobs">
                <Table head={["Data", "Tipo", "Status", "Custo"]}>
                  {(q.data?.jobs ?? []).map((j) => (
                    <tr key={j.id}>
                      <td className="whitespace-nowrap text-fg-muted">{formatDateTime(j.created_at)}</td>
                      <td>
                        <Link href={`/admin/jobs/${j.id}`} className="hover:text-brand-light">
                          {JOB_TYPE_LABEL[j.type] ?? j.type}
                        </Link>
                      </td>
                      <td>
                        <JobStatusBadge status={j.status} />
                      </td>
                      <td>{formatNumber(j.cost_credits)}</td>
                    </tr>
                  ))}
                </Table>
              </TabsContent>
            </Tabs>
            <Card>
              <CardHeader>
                <CardTitle>Ajuste de créditos</CardTitle>
              </CardHeader>
              <CardContent>
                <CreditAdjustForm userId={id} />
              </CardContent>
            </Card>
          </div>
          <ConfirmDialog
            open={open}
            onOpenChange={setOpen}
            title={u.is_blocked ? "Desbloquear usuário" : "Bloquear usuário"}
            description="Informe o motivo (mínimo 5 caracteres). A ação será auditada."
            confirmLabel={u.is_blocked ? "Desbloquear" : "Bloquear"}
            destructive={!u.is_blocked}
            loading={block.isPending}
            onConfirm={() => {
              if (reason.trim().length < 5) {
                toast.error("Informe um motivo com pelo menos 5 caracteres.");
                return;
              }
              block.mutate(
                { block: !u.is_blocked, reason: reason.trim() },
                {
                  onSuccess: () => {
                    toast.success(u.is_blocked ? "Usuário desbloqueado." : "Usuário bloqueado.");
                    setOpen(false);
                    setReason("");
                  },
                },
              );
            }}
          >
            <div className="flex flex-col gap-2">
              <Label htmlFor="block-reason">Motivo</Label>
              <Textarea id="block-reason" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} />
            </div>
            {block.error && <ErrorAlert error={block.error} className="mt-3" />}
          </ConfirmDialog>
        </>
      )}
    </div>
  );
}
