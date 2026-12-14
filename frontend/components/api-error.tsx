import Link from "next/link";
import { AlertTriangle, Clock, Crown, Plug, Wallet } from "lucide-react";
import { ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { formatCredits } from "@/lib/format";

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 402) {
      const b = (error.body ?? {}) as { required?: number; balance?: number };
      return typeof b.required === "number" && typeof b.balance === "number"
        ? `Saldo insuficiente: esta ação custa ${formatCredits(Number(b.required))} e seu saldo é ${b.balance}. Compre créditos ou altere seu plano em Meu Plano.`
        : "Saldo insuficiente para esta ação. Compre créditos ou altere seu plano em Meu Plano.";
    }
    if (error.status === 503) return "Aguardando configuração do provedor. Tente novamente mais tarde.";
    if (error.status === 429) return "Muitas requisições em pouco tempo. Aguarde alguns instantes e tente novamente.";
    return error.message;
  }
  if (error instanceof Error) return error.message;
  return "Ocorreu um erro inesperado.";
}

/** Código de erro do backend (ex.: plan_required, payment_overdue). */
export function errorCode(error: unknown): string | undefined {
  if (!(error instanceof ApiError)) return undefined;
  const c = (error.body as { code?: unknown } | null)?.code;
  return typeof c === "string" ? c : undefined;
}

export function ErrorAlert({ error, className }: { error: unknown; className?: string }) {
  if (!error) return null;
  const status = error instanceof ApiError ? error.status : undefined;
  const code = errorCode(error);
  const plan = code === "plan_required" || code === "payment_overdue";
  const Icon = plan ? Crown : status === 402 ? Wallet : status === 503 ? Plug : status === 429 ? Clock : AlertTriangle;
  const tone =
    plan || status === 402 || status === 503 || status === 429
      ? "border-amber-500/30 bg-amber-500/10 text-amber-200"
      : "border-red-500/30 bg-red-500/10 text-red-200";
  return (
    <div role="alert" className={cn("flex items-start gap-3 rounded-xl border p-3 text-sm", tone, className)}>
      <Icon className="mt-0.5 size-4 shrink-0" />
      <div className="flex-1">
        <p>{errorMessage(error)}</p>
        {status === 402 && (
          <Link href="/app/creditos" className="mt-1 inline-block font-medium text-brand-light underline underline-offset-4">
            Comprar créditos
          </Link>
        )}
        {plan && (
          <Link href="/app/creditos" className="mt-1 inline-block font-medium text-brand-light underline underline-offset-4">
            {code === "payment_overdue" ? "Regularizar pagamento" : "Ver planos e fazer upgrade"}
          </Link>
        )}
      </div>
    </div>
  );
}

export function AccessDenied() {
  return (
    <div className="flex min-h-[50vh] flex-col items-center justify-center gap-3 text-center">
      <div className="flex size-14 items-center justify-center rounded-2xl bg-red-500/10 text-red-300">
        <AlertTriangle className="size-6" />
      </div>
      <h1 className="text-xl font-semibold">Acesso negado</h1>
      <p className="max-w-sm text-sm text-fg-muted">Você não tem permissão para acessar esta área.</p>
      <Link href="/app" className="text-sm text-brand-light underline underline-offset-4">
        Voltar ao início
      </Link>
    </div>
  );
}
