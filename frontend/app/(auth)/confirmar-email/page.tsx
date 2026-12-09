import { Suspense } from "react";
import type { Metadata } from "next";
import { AuthCard } from "@/components/auth/auth-card";
import { VerifyEmail } from "@/components/auth/verify-email";

export const metadata: Metadata = { title: "Confirmar e-mail" };

export default function VerifyEmailPage() {
  return (
    <AuthCard title="Confirmar e-mail" description="Confirme seu e-mail para liberar seus créditos de boas-vindas.">
      <Suspense>
        <VerifyEmail />
      </Suspense>
    </AuthCard>
  );
}
