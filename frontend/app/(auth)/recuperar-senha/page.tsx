import Link from "next/link";
import type { Metadata } from "next";
import { AuthCard } from "@/components/auth/auth-card";
import { ForgotForm } from "@/components/auth/forgot-form";

export const metadata: Metadata = { title: "Recuperar senha" };

export default function ForgotPage() {
  return (
    <AuthCard
      title="Recuperar senha"
      description="Enviaremos um link para redefinir sua senha."
      footer={
        <Link href="/login" className="text-brand-light hover:underline">
          Voltar para o login
        </Link>
      }
    >
      <ForgotForm />
    </AuthCard>
  );
}
