"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { FieldError, Label } from "@/components/ui/label";
import { ErrorAlert } from "@/components/api-error";
import { useRegister } from "@/hooks/use-auth";
import { emailSchema, strongPassword } from "@/lib/validation";

const schema = z.object({
  name: z.string().trim().min(2, "Informe seu nome (mínimo 2 caracteres)").max(120),
  email: emailSchema,
  password: strongPassword,
  accept_terms: z.boolean().refine((v) => v, "É necessário aceitar os termos de uso"),
});
type Values = z.infer<typeof schema>;

export function RegisterForm() {
  const router = useRouter();
  const reg = useRegister();
  const { register, handleSubmit, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { name: "", email: "", password: "", accept_terms: false },
  });
  const onSubmit = handleSubmit(async (v) => {
    try {
      await reg.mutateAsync(v);
      router.replace("/app");
    } catch {
      /* exibido via ErrorAlert */
    }
  });
  const e = formState.errors;
  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        <Label htmlFor="name">Nome</Label>
        <Input id="name" autoComplete="name" aria-invalid={!!e.name} {...register("name")} />
        <FieldError message={e.name?.message} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="email">E-mail</Label>
        <Input id="email" type="email" autoComplete="email" aria-invalid={!!e.email} {...register("email")} />
        <FieldError message={e.email?.message} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="password">Senha</Label>
        <Input id="password" type="password" autoComplete="new-password" aria-invalid={!!e.password} {...register("password")} />
        <p className="text-xs text-fg-muted">Mínimo de 8 caracteres, com letras e números.</p>
        <FieldError message={e.password?.message} />
      </div>
      <div className="flex flex-col gap-2">
        <label className="flex items-start gap-2 text-sm text-fg-muted">
          <input type="checkbox" className="mt-0.5 size-4 accent-[#7C3AED]" aria-label="Aceito os termos de uso" {...register("accept_terms")} />
          <span>
            Li e aceito os{" "}
            <Link href="/termos" target="_blank" className="text-brand-light underline">
              Termos de uso
            </Link>
            , incluindo a política de créditos e reembolso, e a{" "}
            <Link href="/privacidade" target="_blank" className="text-brand-light underline">
              Política de privacidade
            </Link>
            .
          </span>
        </label>
        <FieldError message={e.accept_terms?.message} />
      </div>
      {reg.error && <ErrorAlert error={reg.error} />}
      <Button type="submit" loading={reg.isPending} className="w-full">
        Criar conta
      </Button>
    </form>
  );
}
