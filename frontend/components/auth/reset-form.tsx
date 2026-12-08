"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { CheckCircle2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { FieldError, Label } from "@/components/ui/label";
import { ErrorAlert } from "@/components/api-error";
import { useResetPassword } from "@/hooks/use-auth";
import { strongPassword } from "@/lib/validation";

const schema = z
  .object({ password: strongPassword, confirm: z.string() })
  .refine((v) => v.password === v.confirm, { message: "As senhas não coincidem", path: ["confirm"] });

export function ResetForm() {
  const token = useSearchParams()?.get("token") ?? "";
  const reset = useResetPassword();
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>({
    resolver: zodResolver(schema),
    defaultValues: { password: "", confirm: "" },
  });
  if (!token) return <ErrorAlert error={new Error("Link inválido ou expirado. Solicite um novo link de recuperação.")} />;
  if (reset.isSuccess) {
    return (
      <div className="flex flex-col items-center gap-3 text-center">
        <CheckCircle2 className="size-10 text-emerald-400" />
        <p className="text-sm text-fg-muted">Senha redefinida com sucesso.</p>
        <Button asChild>
          <Link href="/login">Entrar</Link>
        </Button>
      </div>
    );
  }
  return (
    <form onSubmit={handleSubmit((v) => reset.mutate({ token, new_password: v.password }))} noValidate className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        <Label htmlFor="password">Nova senha</Label>
        <Input id="password" type="password" autoComplete="new-password" {...register("password")} />
        <FieldError message={formState.errors.password?.message} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="confirm">Confirmar senha</Label>
        <Input id="confirm" type="password" autoComplete="new-password" {...register("confirm")} />
        <FieldError message={formState.errors.confirm?.message} />
      </div>
      {reset.error && <ErrorAlert error={reset.error} />}
      <Button type="submit" loading={reset.isPending}>
        Redefinir senha
      </Button>
    </form>
  );
}
