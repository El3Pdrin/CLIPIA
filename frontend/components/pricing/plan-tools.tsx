import { Check, Lock } from "lucide-react";
import { TOOL_LABELS, TOOL_ORDER } from "@/lib/constants";
import type { Plan } from "@/lib/types";

/** Ferramentas incluídas no plano (definidas no backend). Planos antigos (legacy) incluem todas. */
export function PlanTools({ plan, showMissing = false }: { plan: Pick<Plan, "tools" | "legacy">; showMissing?: boolean }) {
  const included = new Set(plan.legacy ? TOOL_ORDER : plan.tools ?? []);
  if (!included.size) return null;
  const items = TOOL_ORDER.filter((t) => showMissing || included.has(t));
  return (
    <ul className="mt-3 space-y-1.5 text-xs" aria-label="Ferramentas incluídas">
      {items.map((t) => (
        <li key={t} className={included.has(t) ? "flex gap-2 text-fg" : "flex gap-2 text-fg-muted/70"}>
          {included.has(t) ? <Check className="mt-0.5 size-3.5 shrink-0 text-emerald-400" /> : <Lock className="mt-0.5 size-3.5 shrink-0" />}
          {TOOL_LABELS[t]}{t === "factory" ? " (em breve)" : ""}
        </li>
      ))}
    </ul>
  );
}
