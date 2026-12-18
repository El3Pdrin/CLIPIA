"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { AdminJob, AdminProvider, AdminUser, AdminUserDetail, Audit, Page, Payment, ToolKey } from "@/lib/types";

type Dict = Record<string, unknown>;

/** Normaliza respostas que podem vir como array ou {items,total}. */
export function toItems<T>(data: T[] | Page<T> | { items?: T[] } | undefined | null): T[] {
  if (!data) return [];
  if (Array.isArray(data)) return data;
  return data.items ?? [];
}

export function useAdminDashboard() {
  return useQuery({ queryKey: ["admin", "dashboard"], queryFn: () => api<Dict>("/admin/dashboard") });
}

export function useAdminUsers(q: string, limit = 50, offset = 0) {
  return useQuery({
    queryKey: ["admin", "users", q, limit, offset],
    queryFn: () => api<Page<AdminUser>>("/admin/users", { query: { q, limit, offset } }),
  });
}

export function useAdminUser(id: string) {
  return useQuery({ queryKey: ["admin", "user", id], queryFn: () => api<AdminUserDetail>(`/admin/users/${id}`) });
}

export function useAdminBlock(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { block: boolean; reason: string }) =>
      api<Dict>(`/admin/users/${id}/${v.block ? "block" : "unblock"}`, { method: "POST", body: { reason: v.reason } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin"] }),
  });
}

export function useAdminCredits(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { amount: number; reason: string; idempotencyKey: string }) =>
      api<Dict>(`/admin/users/${id}/credits`, {
        method: "POST",
        body: { amount: v.amount, reason: v.reason },
        idempotencyKey: v.idempotencyKey,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin"] }),
  });
}

export function useAdminJobs(status: string, limit = 50, offset = 0) {
  return useQuery({
    queryKey: ["admin", "jobs", status, limit, offset],
    queryFn: () => api<Page<AdminJob> | AdminJob[]>("/admin/jobs", { query: { status, limit, offset } }),
  });
}

export function useAdminJob(id: string) {
  return useQuery({ queryKey: ["admin", "job", id], queryFn: () => api<AdminJob>(`/admin/jobs/${id}`) });
}

export function useAdminRefund(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (reason: string) => api<Dict>(`/admin/jobs/${id}/refund`, { method: "POST", body: { reason } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin"] }),
  });
}

export function useAdminList<T = Dict>(path: string, query?: Record<string, string | number | undefined>) {
  return useQuery({
    queryKey: ["admin", path, query],
    queryFn: () => api<T[] | Page<T>>(path, { query }),
  });
}

export function useAdminObject(path: string) {
  return useQuery({ queryKey: ["admin", path], queryFn: () => api<Dict>(path) });
}

export function useAdminProviders() {
  return useQuery({
    queryKey: ["admin", "providers"],
    queryFn: () => api<AdminProvider[] | Page<AdminProvider> | Record<string, AdminProvider>>("/admin/providers"),
  });
}

export function useAdminUpdateProvider() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { kind: string; body: { enabled?: boolean; cost_per_unit_cents?: number; options?: Dict } }) =>
      api<AdminProvider>(`/admin/providers/${v.kind}`, { method: "PUT", body: v.body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "providers"] }),
  });
}

export type { Audit, Payment };

export function useAdminAnnouncement() {
  return useMutation({
    mutationFn: (v: { title: string; body: string; link: string | null }) =>
      api<{ recipients: number }>("/admin/announcements", { method: "POST", body: v }),
  });
}

// ---------------------------------------------------------------- moderação
export interface ModerationItem {
  target_type: "post" | "comment" | "message";
  target_id: string;
  report_count: number;
  reasons: Record<string, number>;
  first_at: string;
  last_at: string;
  content: { title: string; body: string; status: string; link: string | null; created_at: string } | null;
  author: { id: string; name: string; username: string | null; email: string; is_blocked: boolean } | null;
  reports: { reason: string; details: string | null; created_at: string; status: string; reporter: string | null }[];
}
export interface ModerationSummary { post: number; comment: number; message: number; total: number }

export function useModerationQueue(params: { status: string; target_type?: string; offset: number }) {
  return useQuery({
    queryKey: ["admin", "reports", params],
    queryFn: () =>
      api<{ items: ModerationItem[]; total: number; summary: ModerationSummary }>("/admin/reports", {
        query: { ...params, limit: 20 },
      }),
    placeholderData: (prev) => prev,
  });
}

export function useResolveReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { target_type: string; target_id: string; action: "remove" | "dismiss"; reason: string; block_author: boolean }) =>
      api<{ reports_closed: number; content_removed: boolean; author_blocked: boolean }>("/admin/reports/resolve", {
        method: "POST",
        body: v,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin"] }),
  });
}

export function useRestorePost() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; reason: string }) =>
      api<void>(`/admin/community/posts/${v.id}/restore`, { method: "POST", body: { reason: v.reason } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin"] }),
  });
}

// ---------------------------------------------------------------- métricas
export interface AdminMetrics {
  days: string[];
  series: Record<"signups" | "revenue_cents" | "credits_consumed" | "jobs" | "posts" | "chat_messages", number[]>;
  totals: {
    credits_consumed_by_tool: { clipes: number; video_3d: number };
    subscriptions_active: number;
    mrr_cents: number;
    posts_active: number;
    comments_period: number;
    reports_open: number;
  };
}

export function useAdminMetrics(days: number) {
  return useQuery({
    queryKey: ["admin", "metrics", days],
    queryFn: () => api<AdminMetrics>("/admin/metrics", { query: { days } }),
    placeholderData: (prev) => prev,
  });
}

// ---------------------------------------------------------------- preços
export interface PricingValue { key: string; label: string; group: string; min: number; max: number; default: number; value: number; overridden: boolean }
export interface PackageCfg { id: string; name: string; credits: number; price_cents: number; active?: boolean }
export interface PlanCfg {
  id: string;
  name: string;
  monthly_credits: number;
  price_cents: number;
  annual_price_cents?: number | null;
  active?: boolean;
  recommended?: boolean;
  features: string[];
  pending?: string[];
  /** Ferramentas liberadas; legacy = plano antigo com acesso total. */
  tools?: ToolKey[];
  legacy?: boolean;
}
/** Custo real (centavos) de um provedor/modelo. Somente admin; nunca exposto a usuários. */
export interface ModelCost {
  id: string;
  provider: string;
  model: string;
  label: string;
  image_cents: number;
  animation_second_cents: number;
  tts_minute_cents: number;
  render_minute_cents: number;
  fixed_cents: number;
  /** LLM: centavos por milhão de tokens de entrada/saída (tabela do fornecedor). */
  input_mtok_cents: number;
  output_mtok_cents: number;
  retry_factor: number;
  active: boolean;
}
export interface AdminPricing {
  values: PricingValue[];
  packages: PackageCfg[];
  plans: PlanCfg[];
  model_costs: ModelCost[];
  story_cost_model: string | null;
  revenue_sources: { label: string; cents_per_credit: number }[];
  revenue_per_credit_cents: number;
  margin_formula: string;
  packages_overridden: boolean;
  plans_overridden: boolean;
  updated_at: string | null;
}

export function useAdminPricing() {
  return useQuery({ queryKey: ["admin", "pricing"], queryFn: () => api<AdminPricing>("/admin/pricing") });
}

export function useUpdatePricing() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      values?: Record<string, number | null>;
      packages?: PackageCfg[];
      plans?: PlanCfg[];
      reset_packages?: boolean;
      reset_plans?: boolean;
      model_costs?: ModelCost[];
      story_cost_model?: string;
      reason: string;
    }) => api<AdminPricing>("/admin/pricing", { method: "PUT", body }),
    onSuccess: (data) => {
      qc.setQueryData(["admin", "pricing"], data);
      qc.invalidateQueries({ queryKey: ["packages"] });
      qc.invalidateQueries({ queryKey: ["plans"] });
      qc.invalidateQueries({ queryKey: ["pricing"] });
    },
  });
}

/** P6: fila manual da reconciliação financeira. */
export type ReconcileManualItem = {
  kind: "payment" | "subscription";
  id: string;
  user_id: string;
  provider: string;
  status: string;
  amount_cents: number;
  reconcile_attempts: number;
  provider_ref: string | null;
  label: string;
  created_at: string | null;
  updated_at: string | null;
  events: { ts?: string; kind?: string }[];
  audit: Audit[];
};

export function useReconcileManual() {
  return useQuery({
    queryKey: ["admin", "reconcile-manual"],
    queryFn: () => api<{ items: ReconcileManualItem[] }>("/admin/reconciliation/manual"),
  });
}

export function useReconcileAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { kind: ReconcileManualItem["kind"]; id: string; action: "retry" | "resolve"; reason?: string }) =>
      api<Dict>(`/admin/reconciliation/${v.kind}/${v.id}/${v.action}`, {
        method: "POST",
        body: v.action === "resolve" ? { reason: v.reason } : undefined,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin"] }),
  });
}
