"use client";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { MailCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { FieldError, Label } from "@/components/ui/label";
import { ErrorAlert } from "@/components/api-error";
import { useForgotPassword } from "@/hooks/use-auth";
import { emailSchema } from "@/lib/validation";

const schema = z.object({ email: emailSchema });

export function ForgotForm() {
  const forgot = useForgotPassword();
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema), defaultValues: { email: "" } });
  if (forgot.isSuccess) {
    return (
      <div className="flex flex-col items-center gap-3 text-center">
        <MailCheck className="size-10 text-brand-light" />
        <p className="text-sm text-fg-muted">Se houver uma conta com este e-mail, você receberá um link para redefinir a senha em instantes.</p>
      </div>
    );
  }
  return (
    <form onSubmit={handleSubmit((v) => forgot.mutate(v.email))} noValidate className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        <Label htmlFor="email">E-mail</Label>
        <Input id="email" type="email" autoComplete="email" aria-invalid={!!formState.errors.email} {...register("email")} />
        <FieldError message={formState.errors.email?.message} />
      </div>
      {forgot.error && <ErrorAlert error={forgot.error} />}
      <Button type="submit" loading={forgot.isPending}>
        Enviar link
      </Button>
    </form>
  );
}
