"use client";
import * as React from "react";
import { AlertTriangle, CalendarClock, Check, Crown, ExternalLink, FlaskConical, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { NativeSelect } from "@/components/ui/select";
import { BillingToggle } from "@/components/pricing/billing-toggle";
import { useBillingProfile, useCancelSubscription, useChangePlan, useMockSubscriptionCharge, usePlans, useSubscribe, useSubscription } from "@/hooks/use-credits";
import { formatBRL, formatDate, formatNumber } from "@/lib/format";
import type { BillingCycle, PayMethod, Subscription } from "@/lib/types";
import { BillingFields, documentOk } from "@/components/credits/billing-fields";
import { cn } from "@/lib/utils";

const STATUS: Record<Subscription["status"], { label: string; variant: "success" | "warning" | "destructive" | "secondary" }> = {
  active: { label: "Ativa", variant: "success" },
  pending: { label: "Aguardando confirmação", variant: "warning" },
  past_due: { label: "Pagamento pendente", variant: "destructive" },
  canceled: { label: "Cancelada", variant: "secondary" },
};

export function SubscriptionPanel() {
  const sub = useSubscription();
  const current = sub.data && sub.data.status !== "canceled" ? sub.data : null;
  return (
    <section className="mb-10">
      <h2 className="mb-1 flex items-center gap-2 text-lg font-semibold">
        <Crown className="size-5 text-brand-light" /> Assinatura
      </h2>
      <p className="mb-4 text-sm text-fg-muted">
        Uma única assinatura para todas as ferramentas. Os créditos do plano entram todo mês e se acumulam enquanto a assinatura estiver ativa.
      </p>
      <ErrorAlert error={sub.error} className="mb-4" />
      {sub.isLoading ? <Skeleton className="h-40" /> : current ? <CurrentPlan sub={current} /> : <PlansGrid />}
    </section>
  );
}

function CurrentPlan({ sub }: { sub: Subscription }) {
  const cancel = useCancelSubscription();
  const mock = useMockSubscriptionCharge();
  const plans = usePlans();
  const change = useChangePlan();
  const [confirm, setConfirm] = React.useState(false);
  const st = STATUS[sub.status];
  const isMock = sub.is_test || sub.provider === "mock";
  const annual = sub.billing_cycle === "annual";
  const target = sub.pending_plan?.id ?? sub.plan_id;
  return (
    <Card className="relative overflow-hidden p-6">
      <div className="pointer-events-none absolute -right-16 -top-16 size-48 rounded-full bg-brand/20 blur-3xl" />
      <div className="relative flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xl font-bold">Plano {sub.plan_name}</span>
            <Badge variant={st.variant}>{sub.cancel_at_period_end ? "Cancelamento agendado" : st.label}</Badge>
            {isMock && <Badge variant="warning">teste</Badge>}
          </div>
          <p className="mt-1 text-sm text-fg-muted">
            {formatNumber(sub.monthly_credits)} créditos por mês · {sub.price_label}/{annual ? "ano" : "mês"}
            {annual && " (cobrança anual, créditos liberados mês a mês)"}
          </p>
          {sub.next_grant && !sub.cancel_at_period_end && (
            <p className="mt-2 text-sm text-fg-muted">
              Próxima liberação: <span className="text-fg">{formatNumber(sub.next_grant.credits)} créditos</span> em {formatDate(sub.next_grant.at)}
            </p>
          )}
          {sub.pending_plan && (
            <p className="mt-2 text-sm text-brand-light">
              Troca para o plano {sub.pending_plan.name} agendada para a próxima cobrança
              {sub.pending_plan.effective_at ? ` (${formatDate(sub.pending_plan.effective_at)})` : ""}
              {sub.pending_plan.price_label ? `: ${sub.pending_plan.price_label}` : ""}
              {sub.pending_plan.monthly_credits ? ` · ${formatNumber(sub.pending_plan.monthly_credits)} créditos/mês` : ""}.
              Até lá, seu plano atual continua valendo.
            </p>
          )}
          {sub.current_period_end && (
            <p className="mt-3 flex items-center gap-1.5 text-sm">
              <CalendarClock className="size-4 text-brand-light" />
              {sub.cancel_at_period_end
                ? `Ativa até ${formatDate(sub.current_period_end)}. Nenhuma nova cobrança será feita.`
                : `Próxima renovação em ${formatDate(sub.current_period_end)}.`}
            </p>
          )}
          {sub.status === "pending" && (
            <p className="mt-3 text-sm text-fg-muted">
              {sub.checkout_url
                ? "Conclua o pagamento da primeira cobrança. Assim que ela for confirmada, os créditos entram na sua carteira."
                : "Aguardando a confirmação do provedor de pagamento."}
            </p>
          )}
          {sub.status === "past_due" && (
            <p className="mt-3 flex items-center gap-1.5 text-sm text-red-300">
              <AlertTriangle className="size-4" /> Há uma cobrança da assinatura em aberto. Pague a cobrança pendente para manter seus créditos mensais.
            </p>
          )}
        </div>
        <div className="flex flex-col gap-2 sm:items-end">
          {sub.status === "pending" && sub.checkout_url && (
            <Button asChild>
              <a href={sub.checkout_url} target="_blank" rel="noopener noreferrer">
                Pagar primeira cobrança <ExternalLink />
              </a>
            </Button>
          )}
          {isMock && (sub.status === "pending" || (sub.status !== "canceled" && !sub.cancel_at_period_end)) && (
            <Button
              variant="secondary"
              size="sm"
              loading={mock.isPending}
              onClick={() =>
                mock.mutate(undefined, {
                  onSuccess: (r) =>
                    r.subscription?.status === "active"
                      ? toast.success("Cobrança de teste aprovada", "Créditos de teste adicionados.")
                      : toast.info("Cobrança enviada", "Aguardando a confirmação do pagamento."),
                  onError: (e) => toast.error("Falha na simulação", e.message),
                })
              }
            >
              <FlaskConical /> {sub.status === "pending" ? "Simular pagamento (teste)" : "Simular próxima cobrança (teste)"}
            </Button>
          )}
          {sub.status === "active" && !sub.cancel_at_period_end && plans.data && plans.data.length > 1 && (
            <label className="flex items-center gap-2 text-sm text-fg-muted">
              Trocar plano
              <NativeSelect
                aria-label="Trocar plano"
                className="h-8 w-auto text-sm"
                value={target}
                disabled={change.isPending}
                onChange={(e) =>
                  change.mutate(e.target.value, {
                    onSuccess: (r) =>
                      toast.success(
                        r.subscription?.pending_plan ? "Troca de plano agendada" : "Troca de plano desfeita",
                        r.subscription?.pending_plan ? "O novo valor e os novos créditos valem a partir da próxima cobrança." : undefined,
                      ),
                    onError: (er) => toast.error("Não foi possível trocar o plano", er.message),
                  })
                }
              >
                {!plans.data.some((p) => p.id === target) && (
                  <option value={target} disabled>
                    {sub.plan_name} (plano atual, não disponível para novas assinaturas)
                  </option>
                )}
                {plans.data.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} · {formatNumber(p.monthly_credits)} créditos/mês
                  </option>
                ))}
              </NativeSelect>
            </label>
          )}
          {!sub.cancel_at_period_end && (
            <Button variant="ghost" size="sm" className="text-red-300" onClick={() => setConfirm(true)}>
              {sub.status === "pending" ? "Desistir da assinatura" : "Cancelar assinatura"}
            </Button>
          )}
        </div>
      </div>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title="Cancelar assinatura?"
        description={
          sub.status === "pending"
            ? "O checkout pendente será descartado."
            : `As próximas cobranças serão interrompidas e nenhum novo crédito de assinatura será liberado após o período pago${
                sub.current_period_end ? ` (até ${formatDate(sub.current_period_end)})` : ""
              }. ${sub.after_end_policy ?? ""}`
        }
        confirmLabel="Cancelar assinatura"
        destructive
        loading={cancel.isPending}
        onConfirm={() =>
          cancel.mutate(undefined, {
            onSuccess: () => {
              setConfirm(false);
              toast.success("Assinatura cancelada");
            },
            onError: (e) => {
              setConfirm(false);
              toast.error("Não foi possível cancelar", e.message);
            },
          })
        }
      />
    </Card>
  );
}

function PlansGrid() {
  const plans = usePlans();
  const subscribe = useSubscribe();
  const profile = useBillingProfile();
  const [method, setMethod] = React.useState<PayMethod>("card");
  const [doc, setDoc] = React.useState("");
  const needDoc = !!profile.data?.document_required;
  // vindo da página pública de preços: /app/creditos?plano=pro&ciclo=annual
  const [cycle, setCycle] = React.useState<BillingCycle>(() =>
    typeof window !== "undefined" && new URLSearchParams(window.location.search).get("ciclo") === "annual" ? "annual" : "monthly",
  );
  const [wanted] = React.useState<string | null>(() =>
    typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("plano") : null,
  );
  if (plans.isLoading) return <Skeleton className="h-56" />;
  if (plans.error) return <ErrorAlert error={plans.error} />;
  const best = wanted ?? plans.data?.find((p) => p.recommended)?.id;
  const busy = (id: string) => subscribe.isPending && typeof subscribe.variables === "object" && subscribe.variables.plan_id === id;
  return (
    <div>
    <BillingToggle value={cycle} onChange={setCycle} className="mb-5" />
    <div className="mb-5">
      <BillingFields profile={profile.data} method={method} onMethod={setMethod} document={doc} onDocument={setDoc} />
    </div>
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
      {plans.data?.map((p) => (
        <Card key={p.id} className={cn("relative flex flex-col p-5", p.id === best && "border-brand/60 shadow-lg shadow-brand/10")}>
          {p.id === best && (
            <Badge className="absolute -top-2.5 left-5">
              <Sparkles className="size-3" /> {p.recommended ? "Recomendado" : "Selecionado"}
            </Badge>
          )}
          <p className="font-semibold">{p.name}</p>
          <p className="mt-2 text-3xl font-bold">
            {cycle === "annual" && p.annual_price_label ? p.annual_price_label : p.price_label}
            <span className="text-sm font-normal text-fg-muted">/{cycle === "annual" ? "ano" : "mês"}</span>
          </p>
          {cycle === "annual" && p.annual_monthly_equivalent_label && (
            <p className="text-xs text-emerald-300">
              Equivale a {p.annual_monthly_equivalent_label}/mês · economia de {formatBRL(p.annual_savings_cents ?? 0)}
            </p>
          )}
          <p className="mt-1 text-sm text-brand-light">{formatNumber(p.monthly_credits)} créditos todo mês</p>
          <ul className="mt-4 flex-1 space-y-2 text-sm text-fg-muted">
            {p.features.map((f) => (
              <li key={f} className="flex gap-2">
                <Check className="mt-0.5 size-4 shrink-0 text-brand-light" /> {f}
              </li>
            ))}
          </ul>
          <Button
            className="mt-5"
            variant={p.id === best ? "default" : "secondary"}
            loading={busy(p.id)}
            disabled={subscribe.isPending || (needDoc && !documentOk(doc))}
            onClick={() =>
              subscribe.mutate({ plan_id: p.id, billing_cycle: cycle, method, cpf_cnpj: needDoc ? doc : undefined }, {
                onSuccess: (r) => {
                  if (r.subscription?.checkout_url) window.open(r.subscription.checkout_url, "_blank", "noopener,noreferrer");
                },
                onError: (e) => toast.error("Não foi possível assinar", e.message),
              })
            }
          >
            Assinar {p.name} {cycle === "annual" ? "(anual)" : ""}
          </Button>
        </Card>
      ))}
    </div>
    </div>
  );
}
