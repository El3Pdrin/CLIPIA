"use client";
import { Check, Infinity as InfinityIcon, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { formatBRL, formatCredits } from "@/lib/format";
import type { Package } from "@/lib/types";
import { cn } from "@/lib/utils";

export function PackagesGrid({
  packages,
  selectedId,
  onSelect,
  actionLabel = "Escolher",
  highlightId = "criador",
}: {
  packages: Package[];
  selectedId?: string | null;
  onSelect?: (p: Package) => void;
  actionLabel?: string;
  highlightId?: string;
}) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {packages.map((p) => {
        const highlight = p.id === highlightId;
        const selected = selectedId === p.id;
        return (
          <Card
            key={p.id}
            data-testid={`package-${p.id}`}
            className={cn(
              "relative flex flex-col gap-4 p-6 transition-all",
              highlight && "border-brand/60 glow",
              selected && "border-brand ring-2 ring-brand/50",
            )}
          >
            {highlight && (
              <Badge className="absolute -top-3 left-6">
                <Sparkles className="size-3" /> Mais popular
              </Badge>
            )}
            <div>
              <h3 className="text-lg font-semibold">{p.name}</h3>
              <p className="mt-1 text-sm text-fg-muted">{formatCredits(p.credits)}</p>
            </div>
            <p className="text-[30px] font-semibold tracking-[-0.03em]">{formatBRL(p.price_cents)}</p>
            <ul className="flex flex-col gap-2 text-sm text-fg-muted">
              <li className="flex items-center gap-2">
                <Check className="size-4 text-brand-light" /> {formatBRL(Math.round(p.price_cents / p.credits))} por crédito
              </li>
              <li className="flex items-center gap-2">
                <InfinityIcon className="size-4 text-brand-light" /> Somam ao seu saldo
              </li>
              <li className="flex items-center gap-2">
                <Check className="size-4 text-brand-light" /> Pix ou cartão
              </li>
            </ul>
            {onSelect && (
              <Button className="mt-auto" variant={highlight || selected ? "default" : "secondary"} onClick={() => onSelect(p)}>
                {selected ? "Selecionado" : actionLabel}
              </Button>
            )}
          </Card>
        );
      })}
    </div>
  );
}
