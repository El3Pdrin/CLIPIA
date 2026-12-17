"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Access, BillingCycle, BillingProfile, FreePlan, PayMethod, Package, Page, Payment, Plan, Pricing, Subscription, Transaction, UpgradeQuote, Wallet } from "@/lib/types";

export function usePackages() {
  return useQuery({ queryKey: ["packages"], queryFn: () => api<Package[]>("/credits/packages"), staleTime: 5 * 60_000 });
}

export function usePricing() {
  return useQuery({ queryKey: ["pricing"], queryFn: () => api<Pricing>("/credits/pricing"), staleTime: 5 * 60_000 });
}

export function useWallet() {
  return useQuery({ queryKey: ["wallet"], queryFn: () => api<Wallet>("/credits/wallet") });
}

export type TxFilter = { kind?: "entradas" | "consumo" | "estornos"; tool?: "clipes" | "video_3d" | "youtube" };

export function useTransactions(limit = 50, offset = 0, filter: TxFilter = {}) {
  return useQuery({
    queryKey: ["transactions", limit, offset, filter],
    queryFn: () => api<Page<Transaction>>("/credits/transactions", { query: { limit, offset, ...filter } }),
    placeholderData: (prev) => prev,
  });
}

export function usePlans() {
  return useQuery({ queryKey: ["plans"], queryFn: () => api<Plan[]>("/subscriptions/plans"), staleTime: 5 * 60_000 });
}

/** Assinatura única. Enquanto aguarda confirmação do provedor, consulta a cada 5 s. */
export function useSubscription() {
  return useQuery({
    queryKey: ["subscription"],
    queryFn: () => api<{ subscription: Subscription | null }>("/subscriptions/me").then((r) => r.subscription),
    refetchInterval: (q) => (q.state.data?.status === "pending" ? 5000 : false),
  });
}

function useSubscriptionMutation<V>(fn: (v: V) => Promise<{ subscription: Subscription | null }>) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => {
      qc.setQueryData(["subscription"], r.subscription);
      invalidateBalance(qc);
    },
  });
}

export function useFreePlan() {
  return useQuery({ queryKey: ["free-plan"], queryFn: () => api<FreePlan>("/subscriptions/free-plan"), staleTime: 5 * 60_000 });
}

/** Assinatura, troca e upgrade enviam Idempotency-Key: a mesma ação confirmada nunca gera uma segunda operação. */
export function useSubscribe() {
  return useSubscriptionMutation(
    (v: { plan_id: string; billing_cycle: BillingCycle; method?: PayMethod; cpf_cnpj?: string; idempotencyKey: string }) => {
      const { idempotencyKey, ...body } = v;
      return api<{ subscription: Subscription }>("/subscriptions", { method: "POST", body, idempotencyKey });
    },
  );
}

export function useChangePlan() {
  return useSubscriptionMutation((v: { plan_id: string; idempotencyKey: string }) =>
    api<{ subscription: Subscription }>("/subscriptions/change-plan", {
      method: "POST",
      body: { plan_id: v.plan_id },
      idempotencyKey: v.idempotencyKey,
    }),
  );
}

/** Ferramentas liberadas e estado de pagamento (apenas exibição: o backend é a autoridade). */
export function useAccess() {
  return useQuery({ queryKey: ["access"], queryFn: () => api<Access>("/access"), staleTime: 30_000 });
}

export function useUpgradeQuote(planId: string | null) {
  return useQuery({
    queryKey: ["upgrade-quote", planId],
    queryFn: () => api<UpgradeQuote>("/subscriptions/upgrade-quote", { query: { plan_id: planId! } }),
    enabled: !!planId,
    staleTime: 0,
  });
}

export function useUpgrade() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ idempotencyKey, ...body }: { plan_id: string; method: PayMethod; cpf_cnpj?: string; idempotencyKey: string }) =>
      api<{ subscription: Subscription }>("/subscriptions/upgrade", { method: "POST", body, idempotencyKey }),
    onSuccess: (r) => qc.setQueryData(["subscription"], r.subscription),
  });
}

export function useCancelSubscription() {
  return useSubscriptionMutation(() => api<{ subscription: Subscription }>("/subscriptions/cancel", { method: "POST" }));
}

export function useMockSubscriptionCharge() {
  return useSubscriptionMutation(() => api<{ subscription: Subscription }>("/subscriptions/mock-charge", { method: "POST" }));
}

export function usePayments() {
  return useQuery({ queryKey: ["payments"], queryFn: () => api<Payment[]>("/payments") });
}

export function usePayment(id: string | null) {
  return useQuery({
    queryKey: ["payment", id],
    queryFn: () => api<Payment>(`/payments/${id}`),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data && q.state.data.status !== "pending" ? false : 4000),
  });
}

export function useBillingProfile() {
  return useQuery({ queryKey: ["billing-profile"], queryFn: () => api<BillingProfile>("/payments/billing-profile") });
}

export function useCheckout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { package_id: string; method: PayMethod; idempotencyKey: string; cpf_cnpj?: string }) =>
      api<Payment>("/payments/checkout", {
        method: "POST",
        body: { package_id: v.package_id, method: v.method, ...(v.cpf_cnpj ? { cpf_cnpj: v.cpf_cnpj } : {}) },
        idempotencyKey: v.idempotencyKey,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["billing-profile"] }),
  });
}

export function useMockApprove() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<Payment>(`/payments/${id}/mock-approve`, { method: "POST" }),
    onSuccess: (p) => {
      qc.setQueryData(["payment", p.id], p);
      invalidateBalance(qc);
    },
  });
}

export function invalidateBalance(qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ["me"] });
  qc.invalidateQueries({ queryKey: ["wallet"] });
  qc.invalidateQueries({ queryKey: ["transactions"] });
  qc.invalidateQueries({ queryKey: ["payments"] });
  qc.invalidateQueries({ queryKey: ["access"] });
  qc.invalidateQueries({ queryKey: ["subscription"] });
}
