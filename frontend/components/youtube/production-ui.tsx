"use client";
import * as React from "react";
import Link from "next/link";
import { Loader2 } from "lucide-react";
import { errorMessage } from "@/components/api-error";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toast";
import { useJob } from "@/hooks/use-projects";
import { useProductionAction, useStartProductionJob } from "@/hooks/use-youtube";
import { api } from "@/lib/api";
import type { Quote } from "@/lib/types";
import { useQueryClient } from "@tanstack/react-query";
import { formatCredits } from "@/lib/format";

/** Etapa cobrada: busca o custo real no backend, pede confirmação e acompanha o job até o fim. */
export function CostedJobButton({
  productionId, step, path, body, label, icon, disabled, sceneId, count, variant = "default", size = "default", autoOpen, description,
}: {
  productionId: string; step: string; path: string; body?: unknown; label: string; icon?: React.ReactNode; disabled?: boolean;
  sceneId?: string; count?: number; variant?: "default" | "outline" | "ghost" | "secondary"; size?: "default" | "sm";
  autoOpen?: boolean; description?: string;
}) {
  const qc = useQueryClient();
  const start = useStartProductionJob(productionId);
  const [open, setOpen] = React.useState(false);
  const [quote, setQuote] = React.useState<Quote | null>(null);
  const [loadingQuote, setLoadingQuote] = React.useState(false);
  const [jobId, setJobId] = React.useState<string | null>(null);
  const refresh = React.useCallback(() => qc.invalidateQueries({ queryKey: ["youtube"] }), [qc]);
  const job = useJob(jobId, (j) => {
    setJobId(null);
    if (j.status === "succeeded") toast.success(`${label}: concluído`);
    else toast.error(`${label}: não concluído`, j.error_message ?? undefined);
    refresh();
  });

  const openDialog = React.useCallback(async () => {
    setOpen(true);
    setQuote(null); // nunca confirmar com um orçamento antigo
    setLoadingQuote(true);
    try {
      setQuote(await api<Quote>(`/youtube/productions/${productionId}/quote`, { query: { step, scene_id: sceneId, count } }));
    } catch (e) {
      toast.error("Não foi possível calcular o custo", errorMessage(e));
      setOpen(false);
    } finally {
      setLoadingQuote(false);
    }
  }, [productionId, step, sceneId, count]);

  const opened = React.useRef(false);
  React.useEffect(() => {
    if (autoOpen && !opened.current) { opened.current = true; void openDialog(); }
  }, [autoOpen, openDialog]);

  const busy = start.isPending || jobId !== null;
  return (
    <>
      <Button variant={variant} size={size} disabled={disabled || busy} onClick={openDialog}>
        {busy ? <Loader2 className="size-4 animate-spin" /> : icon}
        {busy ? `${label}${job.data ? ` ${job.data.progress}%` : "…"}` : label}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-md">
          <DialogTitle>{label}</DialogTitle>
          <DialogDescription>{description ?? "O custo é debitado da sua carteira. Se houver falha técnica, os créditos são devolvidos."}</DialogDescription>
          {loadingQuote || !quote ? <Skeleton className="mt-4 h-20" /> : (
            <div className="mt-4 rounded-xl border border-line bg-bg p-3 text-sm">
              <ul className="space-y-1">
                {quote.breakdown.map((b, i) => <li key={i} className="flex justify-between gap-2"><span className="text-fg-muted">{String(b.item)}</span><span>{String(b.credits)}</span></li>)}
              </ul>
              <p className="mt-2 flex justify-between border-t border-line pt-2 font-semibold"><span>Total</span><span>{formatCredits(quote.credits)}</span></p>
              <p className="mt-1 text-xs text-fg-muted">Saldo atual: {formatCredits(quote.balance)}</p>
              {!quote.sufficient && (
                <p className="mt-1 text-xs text-amber-400">
                  {quote.credits - quote.balance === 1 ? "Falta" : "Faltam"} {formatCredits(quote.credits - quote.balance)}.{" "}
                  <Link href="/app/creditos" className="font-medium text-brand-light underline">Comprar créditos ou alterar plano</Link>
                </p>
              )}
            </div>
          )}
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setOpen(false)}>Cancelar</Button>
            <Button disabled={!quote || !quote.sufficient} loading={start.isPending} onClick={() =>
              start.mutate({ path, body }, {
                onSuccess: (j) => {
                  setOpen(false);
                  if (j.status === "queued" || j.status === "running") setJobId(j.id);
                  else {
                    if (j.status === "succeeded") toast.success(`${label}: concluído`);
                    else toast.error(`${label}: não concluído`, j.error_message ?? undefined);
                    refresh();
                  }
                },
                onError: (e) => toast.error(`Não foi possível iniciar: ${label}`, errorMessage(e)),
              })}>
              Confirmar{quote ? ` (${formatCredits(quote.credits)})` : ""}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}

/** Ação síncrona com toast padronizado. */
export function useAct(productionId: string) {
  const m = useProductionAction(productionId);
  const run = React.useCallback(
    async (path: string, opts: { method?: "POST" | "PATCH" | "PUT" | "DELETE"; body?: unknown; ok?: string } = {}) => {
      try {
        await m.mutateAsync({ path, method: opts.method, body: opts.body });
        if (opts.ok) toast.success(opts.ok);
        return true;
      } catch (e) {
        toast.error(errorMessage(e));
        return false;
      }
    },
    [m],
  );
  return { run, pending: m.isPending };
}
