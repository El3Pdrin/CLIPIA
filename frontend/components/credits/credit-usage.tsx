"use client";

import * as React from "react";
import Link from "next/link";
import { AlertTriangle, BatteryLow, CalendarClock, Gauge, PackagePlus, X } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import type { CreditAlertLevel, CreditUsage } from "@/lib/types";
import { formatDate, formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

export const CREDIT_ALERTS: Record<CreditAlertLevel, { title: string; body: string }> = {
  20: {
    title: "Seus créditos estão acabando!",
    body: "Você já utilizou boa parte do seu saldo. Aproveite para planejar suas próximas criações.",
  },
  10: {
    title: "Atenção! Você está com poucos créditos disponíveis.",
    body: "Compre um pacote extra para continuar criando sem interrupções.",
  },
  0: {
    title: "Seus créditos acabaram!",
    body: "Você pode comprar créditos adicionais agora ou aguardar a próxima renovação do seu plano.",
  },
};

const BUY_HREF = "/app/creditos#pacotes";

/** Tom visual por nível: roxo (20%), âmbar suave (10%) e vermelho discreto (0%). */
const TONE: Record<CreditAlertLevel, { box: string; icon: string; bar: string }> = {
  20: { box: "border-brand/30 bg-brand/10", icon: "bg-brand/20 text-brand-light", bar: "from-brand to-brand-2" },
  10: { box: "border-amber-400/30 bg-amber-400/10", icon: "bg-amber-400/15 text-amber-300", bar: "from-amber-400 to-brand" },
  0: { box: "border-red-400/30 bg-red-500/10", icon: "bg-red-500/15 text-red-300", bar: "from-red-500 to-red-400" },
};

/** Barra de consumo do ciclo atual (página de créditos). */
export function CreditUsageBar({ usage, className }: { usage: CreditUsage; className?: string }) {
  const tone = usage.level === null ? null : TONE[usage.level];
  const remaining = Math.max(0, Math.min(100, usage.remaining_percent));
  return (
    <Card className={cn("animate-fade-up p-5 sm:p-6", className)} aria-label="Consumo de créditos no ciclo">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div className="flex items-center gap-3">
          <span className={cn("flex size-11 items-center justify-center rounded-2xl", tone?.icon ?? "bg-brand/15 text-brand-light")}>
            <Gauge className="size-5" />
          </span>
          <div>
            <p className="text-sm text-fg-muted">Consumo no ciclo atual</p>
            <p className="text-xl font-bold">
              {formatNumber(usage.consumed)} <span className="text-sm font-normal text-fg-muted">de {formatNumber(usage.reference)} créditos do plano</span>
            </p>
          </div>
        </div>
        <div className="text-left sm:text-right">
          <p className="text-2xl font-bold">{usage.remaining_percent}%</p>
          <p className="text-xs text-fg-muted">do plano disponível ({formatNumber(usage.available)} créditos)</p>
        </div>
      </div>
      <div
        className="mt-4 h-2.5 overflow-hidden rounded-full bg-bg2"
        role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={remaining}
        aria-label="Créditos disponíveis em relação ao plano"
      >
        <div className={cn("h-full rounded-full bg-gradient-to-r transition-[width] duration-700 ease-out", tone?.bar ?? "from-brand to-brand-2")}
          style={{ width: `${remaining}%` }} />
      </div>
      <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5 text-xs text-fg-muted">
        <span>{usage.consumed_percent}% consumido</span>
        {usage.reserved > 0 && <span>{formatNumber(usage.reserved)} reservados em gerações (só contam se confirmados)</span>}
        {usage.remaining_percent > 100 && <span className="text-brand-light">Créditos acumulados acima do plano</span>}
        {usage.next_renewal && (
          <span className="flex items-center gap-1"><CalendarClock className="size-3.5" /> Renova em {formatDate(usage.next_renewal)}</span>
        )}
      </div>
      {usage.level !== null && (
        <p className="mt-4 flex items-start gap-2 text-sm">
          <AlertTriangle className={cn("mt-0.5 size-4 shrink-0", usage.level === 0 ? "text-red-300" : usage.level === 10 ? "text-amber-300" : "text-brand-light")} />
          <span><span className="font-medium">{CREDIT_ALERTS[usage.level].title}</span> {CREDIT_ALERTS[usage.level].body}</span>
        </p>
      )}
    </Card>
  );
}

const DISMISS_KEY = "clipia:credit-alert-dismissed";

/** Aviso discreto do dashboard: aparece só quando há um nível atingido; pode ser fechado (volta só em nível mais grave). */
export function CreditAlertBanner({ usage }: { usage: CreditUsage | null | undefined }) {
  const id = usage && usage.level !== null ? `${usage.cycle_started_at ?? ""}:${usage.level}` : null;
  const [dismissed, setDismissed] = React.useState<string | null>(() =>
    typeof window === "undefined" ? null : window.sessionStorage.getItem(DISMISS_KEY));
  if (!usage || usage.level === null || !id || dismissed === id) return null;
  const msg = CREDIT_ALERTS[usage.level];
  const tone = TONE[usage.level];
  const close = () => {
    window.sessionStorage.setItem(DISMISS_KEY, id);
    setDismissed(id);
  };
  return (
    <div role="status" className={cn("animate-fade-up flex flex-col gap-3 rounded-2xl border p-4 sm:flex-row sm:items-center", tone.box)}>
      <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl", tone.icon)}>
        <BatteryLow className="size-5" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="font-medium">{msg.title}</p>
        <p className="text-sm text-fg-muted">
          {msg.body} Restam {formatNumber(usage.available)} de {formatNumber(usage.reference)} créditos do plano.
        </p>
      </div>
      <div className="flex items-center gap-2">
        <Button size="sm" asChild><Link href={BUY_HREF}><PackagePlus className="size-4" /> Comprar créditos extras</Link></Button>
        <Button size="icon" variant="ghost" aria-label="Fechar aviso" onClick={close}><X className="size-4" /></Button>
      </div>
    </div>
  );
}
