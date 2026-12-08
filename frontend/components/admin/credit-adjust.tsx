"use client";
import * as React from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { FieldError, Label } from "@/components/ui/label";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { useAdminCredits } from "@/hooks/use-admin";
import { newIdempotencyKey } from "@/lib/api";
import { formatCredits } from "@/lib/format";

const schema = z.object({
  amount: z
    .number({ message: "Informe a quantidade" })
    .int("Use um número inteiro")
    .min(-100000, "Mínimo -100.000")
    .max(100000, "Máximo 100.000")
    .refine((v) => v !== 0, "A quantidade não pode ser zero"),
  reason: z.string().trim().min(10, "A justificativa deve ter pelo menos 10 caracteres").max(1000),
});
type Values = z.infer<typeof schema>;

export function CreditAdjustForm({ userId }: { userId: string }) {
  const adjust = useAdminCredits(userId);
  const [pending, setPending] = React.useState<(Values & { key: string }) | null>(null);
  const { register, handleSubmit, formState, reset } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { amount: undefined as unknown as number, reason: "" },
  });
  const confirm = async () => {
    if (!pending) return;
    try {
      await adjust.mutateAsync({ amount: pending.amount, reason: pending.reason, idempotencyKey: pending.key });
      toast.success("Créditos ajustados.");
      setPending(null);
      reset({ amount: undefined as unknown as number, reason: "" });
    } catch {
      /* ErrorAlert */
    }
  };
  return (
    <form noValidate className="flex flex-col gap-3" onSubmit={handleSubmit((v) => setPending({ ...v, key: newIdempotencyKey() }))}>
      <div className="flex flex-col gap-2">
        <Label htmlFor="adj-amount">Quantidade (use negativo para debitar)</Label>
        <Input id="adj-amount" type="number" step={1} {...register("amount", { valueAsNumber: true })} />
        <FieldError message={formState.errors.amount?.message} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="adj-reason">Justificativa</Label>
        <Textarea id="adj-reason" rows={3} {...register("reason")} />
        <FieldError message={formState.errors.reason?.message} />
      </div>
      <Button type="submit" className="self-start">
        Ajustar créditos
      </Button>
      <ConfirmDialog
        open={!!pending}
        onOpenChange={(v) => !v && setPending(null)}
        title="Confirmar ajuste de créditos"
        description="A ação será registrada na auditoria."
        confirmLabel="Confirmar ajuste"
        loading={adjust.isPending}
        onConfirm={confirm}
      >
        {pending && (
          <div className="rounded-xl border border-line bg-card p-4 text-sm">
            <p>
              {pending.amount > 0 ? "Adicionar" : "Remover"} <strong>{formatCredits(Math.abs(pending.amount))}</strong>
            </p>
            <p className="mt-1 text-fg-muted">Motivo: {pending.reason}</p>
          </div>
        )}
        {adjust.error && <ErrorAlert error={adjust.error} className="mt-3" />}
      </ConfirmDialog>
    </form>
  );
}
