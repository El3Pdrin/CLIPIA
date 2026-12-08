"use client";
import * as React from "react";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { toast } from "@/components/ui/toast";
import { AdminQueryState } from "@/components/admin/admin-ui";
import { toItems, useAdminProviders, useAdminUpdateProvider } from "@/hooks/use-admin";
import { PROVIDER_LABEL } from "@/lib/constants";
import type { AdminProvider } from "@/lib/types";

function ProviderCard({ p }: { p: AdminProvider }) {
  const update = useAdminUpdateProvider();
  const [cost, setCost] = React.useState(String(p.cost_per_unit_cents ?? 0));
  const save = (body: { enabled?: boolean; cost_per_unit_cents?: number }) =>
    update.mutate(
      { kind: p.kind, body },
      { onSuccess: () => toast.success("Provedor atualizado."), onError: (e) => toast.error("Erro ao atualizar", e.message) },
    );
  return (
    <Card className="flex flex-col gap-4 p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-medium">{PROVIDER_LABEL[p.kind] ?? p.kind}</p>
          <p className="text-xs text-fg-muted">
            {p.label ?? p.provider} · modo {p.mode}
          </p>
        </div>
        <Switch checked={p.enabled !== false} onCheckedChange={(v) => save({ enabled: v })} disabled={update.isPending} label={`Ativar ${p.kind}`} />
      </div>
      <div className="flex flex-wrap gap-2">
        {p.configured ? <Badge variant="success">Configurado</Badge> : <Badge variant="warning">Aguardando configuração</Badge>}
        {p.mode === "mock" && <Badge variant="secondary">mock</Badge>}
        {p.enabled === false && <Badge variant="destructive">Desativado</Badge>}
      </div>
      <form
        className="flex items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          const n = Number(cost);
          if (!Number.isInteger(n) || n < 0) {
            toast.error("Informe um valor inteiro maior ou igual a zero.");
            return;
          }
          save({ cost_per_unit_cents: n });
        }}
      >
        <div className="flex flex-1 flex-col gap-2">
          <Label htmlFor={`cost-${p.kind}`}>Custo por unidade (centavos)</Label>
          <Input id={`cost-${p.kind}`} type="number" min={0} value={cost} onChange={(e) => setCost(e.target.value)} />
        </div>
        <Button type="submit" variant="secondary" loading={update.isPending}>
          Salvar
        </Button>
      </form>
    </Card>
  );
}

export default function AdminProvidersPage() {
  const q = useAdminProviders();
  const items = toItems(q.data as AdminProvider[] | { items?: AdminProvider[] } | undefined);
  return (
    <div>
      <PageHeader title="Provedores" description="Status e configuração não-secreta. Chaves ficam apenas nas variáveis de ambiente do servidor." />
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {items.map((p) => (
          <ProviderCard key={p.kind} p={p} />
        ))}
      </div>
    </div>
  );
}
