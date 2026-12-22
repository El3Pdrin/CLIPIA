"use client";
import * as React from "react";
import { CalendarClock, Coins, Crown, Lock, Package, Receipt } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/empty-state";
import { ErrorAlert } from "@/components/api-error";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/select";
import { CheckoutPanel } from "@/components/credits/checkout-panel";
import { SubscriptionPanel } from "@/components/credits/subscription-panel";
import { CreditUsageBar } from "@/components/credits/credit-usage";
import { useSubscription, useTransactions, useWallet, type TxFilter } from "@/hooks/use-credits";
import { cn } from "@/lib/utils";
import { formatCredits, formatDate, formatDateTime, formatNumber } from "@/lib/format";

const TX_LABEL: Record<string, string> = {
  purchase: "Pacote adicional",
  subscription: "Assinatura",
  welcome: "Boas-vindas",
  expire: "Expiração",
  reserve: "Reserva",
  capture: "Consumo",
  release: "Liberação",
  refund: "Reembolso",
  admin_adjust: "Ajuste administrativo",
  chargeback: "Estorno",
};
const TOOL_LABEL = { clipes: "Clipes", video_3d: "Vídeo 3D", youtube: "Estúdio YouTube" } as const;
const KINDS: { key: TxFilter["kind"]; label: string }[] = [
  { key: undefined, label: "Todas" },
  { key: "entradas", label: "Entradas" },
  { key: "consumo", label: "Consumo" },
  { key: "estornos", label: "Estornos" },
];
const PAGE = 20;

export default function CreditsPage() {
  const wallet = useWallet();
  const sub = useSubscription();
  const b = wallet.data?.breakdown;
  const hasSub = !!sub.data && (sub.data.status === "active" || sub.data.status === "past_due");
  const [filter, setFilter] = React.useState<TxFilter>({});
  const [page, setPage] = React.useState(0);
  const txs = useTransactions(PAGE, page * PAGE, filter);
  const total = txs.data?.total ?? 0;
  const changeFilter = (f: TxFilter) => {
    setFilter(f);
    setPage(0);
  };
  return (
    <div>
      <PageHeader title="Meu Plano" description="Sua carteira única de créditos: assinatura, pacotes adicionais e todo o histórico de uso." />
      <ErrorAlert error={wallet.error} className="mb-4" />
      <div className="mb-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          { label: "Saldo total disponível", value: wallet.data?.balance, icon: Coins, accent: true },
          { label: "Créditos da assinatura", value: b?.subscription, icon: Crown },
          { label: "Créditos adicionais", value: b?.addon, icon: Package },
          { label: "Reservado em processamentos", value: wallet.data?.reserved, icon: Lock },
        ].map((c) => (
          <Card key={c.label} className="flex items-center gap-4 p-5">
            <span className={cn("flex size-11 shrink-0 items-center justify-center rounded-xl", c.accent ? "bg-card-2 text-brand" : "bg-bg2 text-fg-muted")}>
              <c.icon className="size-5" />
            </span>
            <div>
              <p className="text-sm text-fg-muted">{c.label}</p>
              {wallet.isLoading ? <Skeleton className="mt-1 h-7 w-24" /> : <p className="text-[26px] font-semibold leading-tight tracking-tight">{formatNumber(c.value ?? 0)}</p>}
            </div>
          </Card>
        ))}
      </div>
      {!wallet.isLoading && (
        <div className="mb-8 flex flex-wrap gap-x-6 gap-y-2 text-sm text-fg-muted">
          {!!b?.welcome && <span>Boas-vindas: <span className="text-fg">{formatNumber(b.welcome)}</span></span>}
          {!!b?.other && <span>Outros (saldo anterior, ajustes e reembolsos): <span className="text-fg">{formatNumber(b.other)}</span></span>}
          {wallet.data?.next_grant && (
            <span className="flex items-center gap-1.5">
              <CalendarClock className="size-4 text-brand-light" /> Próxima renovação: {formatDate(wallet.data.next_grant.at)} ·{" "}
              <span className="text-fg">+{formatCredits(wallet.data.next_grant.credits)}</span>
            </span>
          )}
          {b?.next_expiration && (
            <span>
              {formatCredits(b.next_expiration.credits)} {b.next_expiration.credits === 1 ? "vence" : "vencem"} em {formatDate(b.next_expiration.at)} (usados primeiro)
            </span>
          )}
        </div>
      )}
      {wallet.data?.usage && <CreditUsageBar usage={wallet.data.usage} className="mb-8" />}

      <SubscriptionPanel />

      <h2 id="pacotes" className="mb-1 scroll-mt-24 text-lg font-semibold">Pacotes adicionais</h2>
      <p className="mb-4 text-sm text-fg-muted">
        {hasSub
          ? "Precisa de mais créditos este mês? Pague com Pix ou cartão; os créditos entram após a confirmação do pagamento."
          : "Disponíveis para assinantes. Assine um plano acima para comprar créditos adicionais."}
      </p>
      {hasSub ? <CheckoutPanel /> : null}

      <div className="mb-4 mt-10 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <h2 className="text-[19px] font-semibold tracking-tight">Extrato de créditos</h2>
        <div className="flex flex-wrap items-center gap-2">
          {KINDS.map((k) => (
            <button
              key={k.label}
              type="button"
              aria-pressed={filter.kind === k.key}
              onClick={() => changeFilter({ ...filter, kind: k.key })}
              className={cn(
                "rounded-full border px-3 py-1 text-sm transition-colors",
                filter.kind === k.key ? "border-brand bg-card-2 text-fg" : "border-line bg-card text-fg-muted hover:text-fg",
              )}
            >
              {k.label}
            </button>
          ))}
          <NativeSelect
            aria-label="Ferramenta"
            className="h-8 w-auto text-sm"
            value={filter.tool ?? ""}
            onChange={(e) => changeFilter({ ...filter, tool: (e.target.value || undefined) as TxFilter["tool"] })}
          >
            <option value="">Todas as ferramentas</option>
            <option value="clipes">Clipes</option>
            <option value="video_3d">Vídeo 3D</option>
            <option value="youtube">Estúdio YouTube</option>
          </NativeSelect>
        </div>
      </div>
      {txs.error && <ErrorAlert error={txs.error} />}
      {txs.isLoading ? (
        <Skeleton className="h-48" />
      ) : txs.data?.items.length ? (
        <Card className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-fg-muted">
              <tr className="border-b border-line">
                <th className="p-4 font-medium">Data</th>
                <th className="p-4 font-medium">Tipo</th>
                <th className="p-4 font-medium">Descrição</th>
                <th className="p-4 font-medium">Ferramenta</th>
                <th className="p-4 text-right font-medium">Valor</th>
                <th className="p-4 text-right font-medium">Saldo</th>
                <th className="p-4 font-medium">ID</th>
              </tr>
            </thead>
            <tbody>
              {txs.data.items.map((t) => (
                <tr key={t.id} className="border-b border-line/60 last:border-0">
                  <td className="whitespace-nowrap p-4 text-fg-muted">{formatDateTime(t.created_at)}</td>
                  <td className="p-4">
                    {TX_LABEL[t.type] ?? t.type} {t.is_test && <Badge variant="warning">teste</Badge>}
                  </td>
                  <td className="p-4 text-fg-muted">{t.description}</td>
                  <td className="whitespace-nowrap p-4 text-fg-muted">{t.tool ? TOOL_LABEL[t.tool] : "—"}</td>
                  <td className={`p-4 text-right font-medium ${t.amount >= 0 ? "text-emerald-300" : "text-red-300"}`}>
                    {t.amount > 0 ? "+" : ""}
                    {formatNumber(t.amount)}
                  </td>
                  <td className="p-4 text-right">{formatNumber(t.balance_after)}</td>
                  <td className="p-4 font-mono text-xs text-fg-muted" title={t.id}>
                    {t.id.slice(0, 8)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {total > PAGE && (
            <div className="flex items-center justify-between border-t border-line p-3 text-sm text-fg-muted">
              <span>
                {page * PAGE + 1}–{Math.min(total, (page + 1) * PAGE)} de {formatNumber(total)}
              </span>
              <div className="flex gap-2">
                <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
                  Anterior
                </Button>
                <Button variant="outline" size="sm" disabled={(page + 1) * PAGE >= total} onClick={() => setPage((p) => p + 1)}>
                  Próxima
                </Button>
              </div>
            </div>
          )}
        </Card>
      ) : (
        !txs.error && (
          <EmptyState
            icon={Receipt}
            title={filter.kind || filter.tool ? "Nenhuma movimentação com esses filtros" : "Nenhuma movimentação ainda"}
            description="Suas compras, assinaturas e consumos aparecerão aqui."
          />
        )
      )}
    </div>
  );
}
