import { Suspense } from "react";
import type { Metadata } from "next";
import { AuthCard } from "@/components/auth/auth-card";
import { ResetForm } from "@/components/auth/reset-form";

export const metadata: Metadata = { title: "Redefinir senha" };

export default function ResetPage() {
  return (
    <AuthCard title="Redefinir senha" description="Escolha uma nova senha para sua conta.">
      <Suspense>
        <ResetForm />
      </Suspense>
    </AuthCard>
  );
}
