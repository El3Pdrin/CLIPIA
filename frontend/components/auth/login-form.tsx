"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { FieldError, Label } from "@/components/ui/label";
import { ErrorAlert } from "@/components/api-error";
import { useLogin } from "@/hooks/use-auth";
import { emailSchema } from "@/lib/validation";

const schema = z.object({
  email: emailSchema,
  password: z.string().min(1, "Informe sua senha"),
});
type Values = z.infer<typeof schema>;

/** Só caminhos internos: rejeita "//host", "/\\host", esquemas e qualquer coisa que resolva para outra origem. */
export function safeNext(next: string | null, origin = "https://clipia.local"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || /[\\\s]/.test(next)) return "/app";
  try {
    const url = new URL(next, origin);
    return url.origin === origin ? url.pathname + url.search + url.hash : "/app";
  } catch {
    return "/app";
  }
}

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const login = useLogin();
  const { register, handleSubmit, formState } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { email: "", password: "" } });
  const onSubmit = handleSubmit(async (v) => {
    try {
      await login.mutateAsync(v);
      router.replace(safeNext(params?.get("next") ?? null));
    } catch {
      /* exibido via ErrorAlert */
    }
  });
  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        <Label htmlFor="email">E-mail</Label>
        <Input id="email" type="email" autoComplete="email" aria-invalid={!!formState.errors.email} {...register("email")} />
        <FieldError message={formState.errors.email?.message} />
      </div>
      <div className="flex flex-col gap-2">
        <div className="flex items-center justify-between">
          <Label htmlFor="password">Senha</Label>
          <Link href="/recuperar-senha" className="text-xs text-brand-light hover:underline">
            Esqueci minha senha
          </Link>
        </div>
        <Input id="password" type="password" autoComplete="current-password" aria-invalid={!!formState.errors.password} {...register("password")} />
        <FieldError message={formState.errors.password?.message} />
      </div>
      {login.error && <ErrorAlert error={login.error} />}
      <Button type="submit" loading={login.isPending} className="w-full">
        Entrar
      </Button>
    </form>
  );
}
