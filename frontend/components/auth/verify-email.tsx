"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, Gift } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { useResendEmail, useVerifyEmail } from "@/hooks/use-auth";
import { formatCredits } from "@/lib/format";

/** Confirmação por clique (e não ao abrir): leitores automáticos de e-mail não consomem o link. */
export function VerifyEmail() {
  const token = useSearchParams()?.get("token") ?? "";
  const verify = useVerifyEmail();
  if (!token) return <ErrorAlert error={new Error("Link inválido ou expirado. Entre na sua conta e reenvie o e-mail.")} />;
  if (verify.data) {
    const n = verify.data.credits_granted;
    return (
      <div className="flex flex-col items-center gap-3 text-center">
        <CheckCircle2 className="size-10 text-emerald-400" />
        <p className="text-sm text-fg-muted">
          {n > 0 ? `E-mail confirmado! ${formatCredits(n)} ${n === 1 ? "foi adicionado" : "foram adicionados"} à sua conta.` : "Este e-mail já foi confirmado."}
        </p>
        <Button asChild>
          <Link href="/app">Ir para o painel</Link>
        </Button>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-4">
      {verify.error && <ErrorAlert error={verify.error} />}
      <Button loading={verify.isPending} onClick={() => verify.mutate(token)}>
        Confirmar e-mail
      </Button>
    </div>
  );
}

/** Aviso do painel enquanto os créditos de boas-vindas aguardam a confirmação do e-mail. */
export function WelcomeBonusBanner({ credits, email }: { credits?: number; email?: string }) {
  const resend = useResendEmail();
  if (!credits) return null;
  return (
    <div role="status" className="animate-fade-up flex flex-col gap-3 rounded-2xl border border-brand/30 bg-brand/10 p-4 sm:flex-row sm:items-center">
      <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-brand/20 text-brand-light">
        <Gift className="size-5" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="font-medium">Confirme seu e-mail e ganhe {formatCredits(credits)}</p>
        <p className="break-words text-sm text-fg-muted">Enviamos um link para {email}. Não chegou? Veja o spam ou reenvie.</p>
      </div>
      <Button
        size="sm"
        loading={resend.isPending}
        disabled={resend.isSuccess}
        onClick={() =>
          resend.mutate(undefined, {
            onSuccess: () => toast.success("E-mail de confirmação enviado"),
            onError: (e) => toast.error("Não foi possível reenviar", e.message),
          })
        }
      >
        {resend.isSuccess ? "E-mail enviado" : "Reenviar e-mail"}
      </Button>
    </div>
  );
}
