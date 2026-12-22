"use client";
import type { BillingCycle } from "@/lib/types";
import { cn } from "@/lib/utils";

/** Alternância Mensal / Anual (o desconto anual vem da API). */
export function BillingToggle({
  value,
  onChange,
  discount = 15,
  className,
}: {
  value: BillingCycle;
  onChange: (c: BillingCycle) => void;
  discount?: number;
  className?: string;
}) {
  const opts: { key: BillingCycle; label: string }[] = [
    { key: "monthly", label: "Mensal" },
    { key: "annual", label: "Anual" },
  ];
  return (
    <div className={cn("flex items-center justify-center", className)}>
      <div role="radiogroup" aria-label="Ciclo de cobrança" className="inline-flex rounded-full border border-line bg-bg2 p-1">
        {opts.map((o) => (
          <button
            key={o.key}
            type="button"
            role="radio"
            aria-checked={value === o.key}
            onClick={() => onChange(o.key)}
            className={cn(
              "flex items-center gap-2 rounded-full px-4 py-1.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand",
              value === o.key ? "bg-brand text-on-brand" : "text-fg-muted hover:text-white",
            )}
          >
            {o.label}
            {o.key === "annual" && (
              <span className={cn("rounded-full px-1.5 py-0.5 text-[10px] font-semibold", value === o.key ? "bg-black/15" : "bg-emerald-500/15 text-emerald-300")}>
                −{discount}%
              </span>
            )}
          </button>
        ))}
      </div>
    </div>
  );
}
