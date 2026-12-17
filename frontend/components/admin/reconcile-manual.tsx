"use client";
import * as React from "react";
import Link from "next/link";
import { AlertTriangle, RotateCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { toast } from "@/components/ui/toast";
import { AdminQueryState, Table } from "@/components/admin/admin-ui";
import { type ReconcileManualItem, useReconcileAction, useReconcileManual } from "@/hooks/use-admin";
import { formatBRL, formatDateTime } from "@/lib/format";

const KIND_LABEL = { payment: "Pagamento", subscription: "Assinatura" } as const;

/** P6: registros que a reconciliação automática não resolveu (divergências e tentativas esgotadas). */
export function ReconcileManualQueue() {
  const q = useReconcileManual();
  const act = useReconcileAction();
  const [open, setOpen] = React.useState<ReconcileManualItem | null>(null);
  const [resolving, setResolving] = React.useState<ReconcileManualItem | null>(null);
  const [reason, setReason] = React.useState("");
  const items = q.data?.items ?? [];

  const retry = (it: ReconcileManualItem) =>
    act.mutate({ kind: it.kind, id: it.id, action: "retry" }, {
      onSuccess: () => toast.success("Voltou para a reconciliação", "Será consultado no Asaas na próxima rodada."),
      onError: (e) => toast.error("Não foi possível reconsultar", e.message),
    });

  return (
    <Card className="mb-6 p-4">
      <h2 className="mb-1 flex items-center gap-2 font-semibold">
        <AlertTriangle className="size-4 text-amber-300" /> Fila manual da reconciliação
        {items.length > 0 && <Badge variant="warning">{items.length}</Badge>}
      </h2>
      <p className="mb-3 text-sm text-fg-muted">
        Registros que a reconciliação automática não resolveu. Nada aqui cria cobranças ou altera créditos: “Reconsultar” só
        volta o registro para a consulta ao Asaas; “Marcar resolvido” o retira da reconciliação, com motivo auditado.
      </p>
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {q.data && items.length === 0 && <p className="text-sm text-fg-muted">Nenhum item na fila manual.</p>}
      {items.length > 0 && (
        <Table head={["Tipo", "Usuário", "Descrição", "Valor", "Status", "Tentativas", "Atualizado", "Ações"]}>
          {items.map((it) => (
            <tr key={`${it.kind}:${it.id}`}>
              <td>{KIND_LABEL[it.kind]}</td>
              <td>
                <Link href={`/admin/usuarios/${it.user_id}`} className="text-brand-light hover:underline">
                  ver
                </Link>
              </td>
              <td className="max-w-56 truncate" title={it.provider_ref ?? undefined}>
                {it.label}
              </td>
              <td>{formatBRL(it.amount_cents)}</td>
              <td>{it.status}</td>
              <td>{it.reconcile_attempts}</td>
              <td className="whitespace-nowrap text-fg-muted">{it.updated_at ? formatDateTime(it.updated_at) : "—"}</td>
              <td className="whitespace-nowrap">
                <div className="flex gap-1">
                  <Button size="sm" variant="ghost" onClick={() => setOpen(it)}>
                    Histórico
                  </Button>
                  <Button size="sm" variant="secondary" loading={act.isPending && act.variables?.id === it.id} onClick={() => retry(it)}>
                    <RotateCw /> Reconsultar
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => { setReason(""); setResolving(it); }}>
                    Marcar resolvido
                  </Button>
                </div>
              </td>
            </tr>
          ))}
        </Table>
      )}
      <ConfirmDialog
        open={!!open}
        onOpenChange={(v) => !v && setOpen(null)}
        title={open ? `${KIND_LABEL[open.kind]} ${open.id}` : "Histórico"}
        confirmLabel="Fechar"
        onConfirm={() => setOpen(null)}
      >
        {open && (
          <div className="max-h-80 space-y-3 overflow-y-auto text-xs">
            <div>
              <p className="mb-1 font-medium">Eventos</p>
              <ul className="space-y-0.5 font-mono text-fg-muted">
                {open.events.map((e, i) => (
                  <li key={i}>
                    {e.ts ? formatDateTime(e.ts) : "—"} · {e.kind}
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <p className="mb-1 font-medium">Auditoria</p>
              <ul className="space-y-0.5 font-mono text-fg-muted">
                {open.audit.map((a) => (
                  <li key={a.id}>
                    {formatDateTime(a.created_at)} · {a.action}
                    {a.reason ? ` · ${a.reason}` : ""}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </ConfirmDialog>
      <ConfirmDialog
        open={!!resolving}
        onOpenChange={(v) => !v && !act.isPending && setResolving(null)}
        title="Marcar como resolvido?"
        description="O registro sai da reconciliação automática. Status, cobranças e créditos não são alterados."
        confirmLabel="Marcar resolvido"
        loading={act.isPending}
        onConfirm={() => {
          if (!resolving || reason.trim().length < 5) {
            toast.error("Informe o motivo", "Mínimo de 5 caracteres.");
            return;
          }
          act.mutate({ kind: resolving.kind, id: resolving.id, action: "resolve", reason: reason.trim() }, {
            onSuccess: () => {
              setResolving(null);
              toast.success("Marcado como resolvido");
            },
            onError: (e) => toast.error("Não foi possível marcar", e.message),
          });
        }}
      >
        <Label htmlFor="reconcile-reason">Motivo</Label>
        <Textarea id="reconcile-reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000} rows={3} />
      </ConfirmDialog>
    </Card>
  );
}
