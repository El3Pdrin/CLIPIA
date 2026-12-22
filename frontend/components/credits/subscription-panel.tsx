"use client";
import * as React from "react";
import { AlertTriangle, ArrowUpCircle, CalendarClock, Check, Copy, Crown, ExternalLink, FlaskConical, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { NativeSelect } from "@/components/ui/select";
import { BillingToggle } from "@/components/pricing/billing-toggle";
import {
  invalidateBalance, useAccess, useBillingProfile, useCancelSubscription, useChangePlan, useMockApprove, useMockSubscriptionCharge,
  usePayment, usePlans, useSubscribe, useSubscription, useUpgrade, useUpgradeQuote,
} from "@/hooks/use-credits";
import { useQueryClient } from "@tanstack/react-query";
import { PlanTools } from "@/components/pricing/plan-tools";
import { formatBRL, formatCredits, formatDate } from "@/lib/format";
import { newIdempotencyKey } from "@/lib/api";
import type { BillingCycle, PayMethod, Plan, Subscription } from "@/lib/types";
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
      <h2 className="mb-1 flex items-center gap-2 text-[19px] font-semibold tracking-tight">
        <Crown className="size-5 text-brand-light" /> Assinatura
      </h2>
      <p className="mb-4 text-sm text-fg-muted">
        Uma única assinatura e uma única carteira de créditos. Cada plano libera as ferramentas indicadas; os créditos do plano
        entram todo mês e se acumulam enquanto a assinatura estiver ativa.
      </p>
      <AccessBanner />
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
  const [upgradeTo, setUpgradeTo] = React.useState<string | null>(null);
  const [changeTo, setChangeTo] = React.useState<{ plan: Plan | null; id: string; key: string } | null>(null);
  const st = STATUS[sub.status];
  const isMock = sub.is_test || sub.provider === "mock";
  const annual = sub.billing_cycle === "annual";
  const target = sub.pending_plan?.id ?? sub.plan_id;
  return (
    <Card className="relative overflow-hidden p-6">
      <div className="pointer-events-none absolute -right-16 -top-16 size-48 rounded-full bg-brand/[0.06] blur-3xl" />
      <div className="relative flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xl font-bold">Plano {sub.plan_name}</span>
            <Badge variant={st.variant}>{sub.cancel_at_period_end ? "Cancelamento agendado" : st.label}</Badge>
            {isMock && <Badge variant="warning">teste</Badge>}
          </div>
          <p className="mt-1 text-sm text-fg-muted">
            {formatCredits(sub.monthly_credits)} por mês · {sub.price_label}/{annual ? "ano" : "mês"}
            {annual && " (cobrança anual, créditos liberados mês a mês)"}
          </p>
          {sub.next_grant && !sub.cancel_at_period_end && (
            <p className="mt-2 text-sm text-fg-muted">
              Próxima liberação: <span className="text-fg">{formatCredits(sub.next_grant.credits)}</span> em {formatDate(sub.next_grant.at)}
            </p>
          )}
          {sub.pending_plan && (
            <p className="mt-2 text-sm text-brand-light">
              Troca para o plano {sub.pending_plan.name} agendada para a próxima cobrança
              {sub.pending_plan.effective_at ? ` (${formatDate(sub.pending_plan.effective_at)})` : ""}
              {sub.pending_plan.price_label ? `: ${sub.pending_plan.price_label}` : ""}
              {sub.pending_plan.monthly_credits ? ` · ${formatCredits(sub.pending_plan.monthly_credits)}/mês` : ""}.
              Até lá, seu plano atual continua valendo.
            </p>
          )}
          {sub.pending_upgrade && <PendingUpgrade sub={sub} />}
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
                disabled={change.isPending || !!sub.pending_upgrade}
                onChange={(e) => {
                  const p = plans.data?.find((x) => x.id === e.target.value);
                  if (p && p.id !== sub.plan_id && planCharge(p, annual) > sub.amount_cents) {
                    setUpgradeTo(p.id); // upgrade: vale após o pagamento da diferença proporcional
                    return;
                  }
                  setChangeTo({ plan: p ?? null, id: e.target.value, key: newIdempotencyKey() }); // confirma antes de trocar
                }}
              >
                {!plans.data.some((p) => p.id === target) && (
                  <option value={target} disabled>
                    {sub.plan_name} (plano atual, não disponível para novas assinaturas)
                  </option>
                )}
                {plans.data.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} · {formatCredits(p.monthly_credits)}/mês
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
      <UpgradeDialog planId={upgradeTo} onClose={() => setUpgradeTo(null)} />
      <ConfirmDialog
        open={!!changeTo}
        onOpenChange={(v) => !v && !change.isPending && setChangeTo(null)}
        title={changeTo?.id === sub.plan_id ? "Desfazer a troca de plano?" : `Trocar para o plano ${changeTo?.plan?.name ?? ""}?`}
        description={
          changeTo?.id === sub.plan_id
            ? `Você continua no plano ${sub.plan_name}, com o valor e os créditos atuais.`
            : `A troca vale a partir da próxima cobrança${sub.current_period_end ? ` (${formatDate(sub.current_period_end)})` : ""}: ` +
              `${changeTo?.plan ? `${formatBRL(planCharge(changeTo.plan, annual))}/${annual ? "ano" : "mês"} e ` +
                `${formatCredits(changeTo.plan.monthly_credits)} por mês` : "novo valor e novos créditos"}. Nada é cobrado agora e ` +
              "seu plano atual continua valendo até lá."
        }
        confirmLabel={changeTo?.id === sub.plan_id ? "Desfazer troca" : "Confirmar troca"}
        loading={change.isPending}
        onConfirm={() => {
          if (!changeTo) return;
          change.mutate({ plan_id: changeTo.id, idempotencyKey: changeTo.key }, {
            onSuccess: (r) => {
              setChangeTo(null);
              toast.success(
                r.subscription?.pending_plan ? "Troca de plano agendada" : "Troca de plano desfeita",
                r.subscription?.pending_plan ? "O novo valor e os novos créditos valem a partir da próxima cobrança." : undefined,
              );
            },
            onError: (er) => {
              setChangeTo(null);
              toast.error("Não foi possível trocar o plano", er.message);
            },
          });
        }}
      />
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
  const [confirmPlan, setConfirmPlan] = React.useState<{ plan: Plan; key: string } | null>(null);
  const [wanted] = React.useState<string | null>(() =>
    typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("plano") : null,
  );
  if (plans.isLoading) return <Skeleton className="h-56" />;
  if (plans.error) return <ErrorAlert error={plans.error} />;
  const best = wanted ?? plans.data?.find((p) => p.recommended)?.id;
  const busy = (id: string) => subscribe.isPending && subscribe.variables?.plan_id === id;
  return (
    <div>
    <BillingToggle value={cycle} onChange={setCycle} className="mb-5" />
    <div className="mb-5">
      <BillingFields profile={profile.data} method={method} onMethod={setMethod} document={doc} onDocument={setDoc} />
    </div>
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
      {plans.data?.map((p) => (
        <Card key={p.id} className={cn("relative flex flex-col p-5", p.id === best && "border-brand/60 bg-card-2")}>
          {p.id === best && (
            <Badge className="absolute -top-2.5 left-5 border-brand bg-brand font-semibold text-on-brand">
              <Sparkles className="size-3" /> {p.recommended ? "Recomendado" : "Selecionado"}
            </Badge>
          )}
          <p className="font-semibold">{p.name}</p>
          <p className="mt-2 whitespace-nowrap text-[30px] font-semibold tracking-[-0.03em]">
            {cycle === "annual" && p.annual_price_label ? p.annual_price_label : p.price_label}
            <span className="text-sm font-normal text-fg-muted">/{cycle === "annual" ? "ano" : "mês"}</span>
          </p>
          {cycle === "annual" && p.annual_monthly_equivalent_label && (
            <p className="text-xs text-emerald-300">
              Equivale a {p.annual_monthly_equivalent_label}/mês · economia de {formatBRL(p.annual_savings_cents ?? 0)}
            </p>
          )}
          <p className="mt-1.5 text-sm font-medium text-fg">{formatCredits(p.monthly_credits)} todo mês</p>
          <PlanTools plan={p} />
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
            onClick={() => setConfirmPlan({ plan: p, key: newIdempotencyKey() })}
          >
            Assinar {p.name} {cycle === "annual" ? "(anual)" : ""}
          </Button>
        </Card>
      ))}
    </div>
    <ConfirmDialog
      open={!!confirmPlan}
      onOpenChange={(v) => !v && !subscribe.isPending && setConfirmPlan(null)}
      title={confirmPlan ? `Assinar o plano ${confirmPlan.plan.name}?` : "Assinar plano"}
      description={
        confirmPlan
          ? `Cobrança ${cycle === "annual" ? "anual" : "mensal"} de ${formatBRL(planCharge(confirmPlan.plan, cycle === "annual"))} ` +
            `via ${method === "pix" ? "Pix" : method === "boleto" ? "boleto" : "cartão"}, renovada automaticamente até você cancelar. ` +
            `${formatCredits(confirmPlan.plan.monthly_credits)} por mês, liberados somente após a confirmação do pagamento.`
          : undefined
      }
      confirmLabel="Confirmar assinatura"
      loading={subscribe.isPending}
      onConfirm={() => {
        if (!confirmPlan) return;
        subscribe.mutate(
          { plan_id: confirmPlan.plan.id, billing_cycle: cycle, method, cpf_cnpj: needDoc ? doc : undefined, idempotencyKey: confirmPlan.key },
          {
            onSuccess: (r) => {
              setConfirmPlan(null);
              if (r.subscription?.checkout_url) window.open(r.subscription.checkout_url, "_blank", "noopener,noreferrer");
            },
            onError: (e) => {
              setConfirmPlan(null);
              toast.error("Não foi possível assinar", e.message);
            },
          },
        );
      }}
    />
    </div>
  );
}

function planCharge(p: Plan, annual: boolean): number {
  return annual ? p.annual_price_cents ?? 0 : p.price_cents;
}

/** Tolerância de pagamento e bloqueio (estado calculado pelo backend). */
export function AccessBanner() {
  const access = useAccess();
  const a = access.data;
  if (!a?.enforced || (a.state !== "grace" && a.state !== "blocked")) return null;
  const blocked = a.state === "blocked";
  return (
    <div role="alert" className={cn("mb-4 flex items-start gap-3 rounded-xl border p-3 text-sm",
      blocked ? "border-red-500/30 bg-red-500/10 text-red-200" : "border-amber-500/30 bg-amber-500/10 text-amber-200")}>
      <AlertTriangle className="mt-0.5 size-4 shrink-0" />
      <p>
        {blocked
          ? "O pagamento da assinatura está em atraso: novas gerações estão bloqueadas. Seus projetos e conteúdos continuam disponíveis."
          : `O pagamento da assinatura venceu. Seu acesso segue normal até ${a.grace_until ? formatDate(a.grace_until) : "o fim da tolerância"}.`}{" "}
        O acesso volta automaticamente quando o pagamento for confirmado.
      </p>
    </div>
  );
}

function UpgradeDialog({ planId, onClose }: { planId: string | null; onClose: () => void }) {
  const quote = useUpgradeQuote(planId);
  const upgrade = useUpgrade();
  const [method, setMethod] = React.useState<PayMethod>("pix");
  // nova chave a cada upgrade aberto; repetir o clique no mesmo diálogo reusa a chave (mesma operação)
  const [keyFor, setKeyFor] = React.useState({ planId, key: newIdempotencyKey() });
  if (keyFor.planId !== planId) setKeyFor({ planId, key: newIdempotencyKey() });
  const key = keyFor.key;
  const q = quote.data;
  return (
    <ConfirmDialog
      open={!!planId}
      onOpenChange={(v) => !v && onClose()}
      title={q ? `Upgrade para o plano ${q.plan_name}` : "Upgrade de plano"}
      confirmLabel={q ? `Gerar cobrança de ${q.price_label}` : "Gerar cobrança"}
      loading={upgrade.isPending}
      onConfirm={() => {
        if (!planId || !q) return;
        upgrade.mutate({ plan_id: planId, method, idempotencyKey: key }, {
          onSuccess: (r) => {
            onClose();
            const url = r.subscription.pending_upgrade?.checkout_url;
            if (url && method !== "pix") window.open(url, "_blank", "noopener,noreferrer");
            toast.info("Cobrança do upgrade gerada", "O novo plano vale assim que o pagamento for confirmado.");
          },
          onError: (e) => toast.error("Não foi possível gerar o upgrade", e.message),
        });
      }}
    >
      {quote.isLoading ? <Skeleton className="h-24" /> : quote.error ? <ErrorAlert error={quote.error} /> : q && (
        <div className="space-y-2 text-sm">
          <p>
            Diferença proporcional pelos {q.days_left} dias restantes do período pago: <strong>{q.price_label}</strong>
            {q.minimum_applied ? " (valor mínimo de cobrança)" : ""}.
          </p>
          {q.credits_now > 0 && <p>{formatCredits(q.credits_now)} somados ao saldo assim que o pagamento for confirmado.</p>}
          {q.schedule.length > 0 && (
            <p>Nas próximas {q.schedule.length} liberações mensais do plano anual: mais {formatCredits(q.monthly_credit_diff)} por mês.</p>
          )}
          <p className="text-fg-muted">
            A data da próxima cobrança não muda. A partir dela, o valor passa a {q.next_price_label} e o plano libera{" "}
            {formatCredits(q.to_monthly_credits)} por mês. Nada muda antes da confirmação do pagamento.
          </p>
          <label className="flex items-center gap-2 pt-1">
            Pagar com
            <NativeSelect aria-label="Meio de pagamento" className="h-8 w-auto text-sm" value={method}
              onChange={(e) => setMethod(e.target.value as PayMethod)}>
              <option value="pix">Pix</option>
              <option value="card">Cartão</option>
              <option value="boleto">Boleto</option>
            </NativeSelect>
          </label>
        </div>
      )}
    </ConfirmDialog>
  );
}

function PendingUpgrade({ sub }: { sub: Subscription }) {
  const u = sub.pending_upgrade!;
  const approve = useMockApprove();
  const qc = useQueryClient();
  // Consulta o pagamento (o backend confirma no provedor); ao sair de "pendente", atualiza plano, saldo e acesso.
  const pay = usePayment(u.payment_id);
  const status = pay.data?.status;
  React.useEffect(() => {
    if (status && status !== "pending") invalidateBalance(qc);
  }, [status, qc]);
  const isMock = sub.is_test || sub.provider === "mock";
  return (
    <div className="mt-3 rounded-xl border border-brand/30 bg-card-2 p-3 text-sm">
      <p className="flex items-center gap-1.5 font-medium">
        <ArrowUpCircle className="size-4 text-brand-light" /> Upgrade para o plano {u.plan_name} aguardando pagamento ({u.price_label})
      </p>
      <p className="mt-1 text-fg-muted">Seu plano atual continua valendo até o pagamento ser confirmado.</p>
      <div className="mt-2 flex flex-wrap gap-2">
        {u.checkout_url && (
          <Button asChild size="sm">
            <a href={u.checkout_url} target="_blank" rel="noopener noreferrer">Pagar agora <ExternalLink /></a>
          </Button>
        )}
        {u.bank_slip_url && (
          <Button asChild size="sm" variant="secondary">
            <a href={u.bank_slip_url} target="_blank" rel="noopener noreferrer">Boleto <ExternalLink /></a>
          </Button>
        )}
        {u.pix_qr_code && (
          <Button size="sm" variant="secondary" onClick={() => {
            void navigator.clipboard?.writeText(u.pix_qr_code ?? "");
            toast.success("Código Pix copiado");
          }}>
            <Copy /> Copiar código Pix
          </Button>
        )}
        {isMock && (
          <Button size="sm" variant="secondary" loading={approve.isPending}
            onClick={() => approve.mutate(u.payment_id, {
              onSuccess: () => toast.success("Pagamento de teste aprovado"),
              onError: (e) => toast.error("Falha na simulação", e.message),
            })}>
            <FlaskConical /> Simular pagamento (teste)
          </Button>
        )}
      </div>
    </div>
  );
}
