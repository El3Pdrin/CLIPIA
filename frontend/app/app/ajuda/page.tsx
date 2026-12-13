import type { Metadata } from "next";
import Link from "next/link";
import { Coins, RotateCcw } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Card } from "@/components/ui/card";
import { FaqList } from "@/components/landing/faq-list";
import { REFUND_POLICY } from "@/lib/faq";

export const metadata: Metadata = { title: "Ajuda" };

export default function HelpPage() {
  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Ajuda" description="Dúvidas frequentes e regras de créditos." />
      <div className="mb-8 grid gap-4 md:grid-cols-2">
        <Card className="p-5">
          <Coins className="size-5 text-brand-light" />
          <p className="mt-3 font-medium">Regras de créditos</p>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-fg-muted">
            <li>Os créditos do plano se acumulam enquanto a assinatura estiver ativa.</li>
            <li>O custo aparece antes de cada ação.</li>
            <li>Créditos ficam reservados durante o processamento e são confirmados ao final.</li>
            <li>No Vídeo 3D, criar o roteiro é grátis dentro do limite por projeto.</li>
            <li>Trocar texto, legenda, música ou imagem de uma cena: o custo aparece antes de aplicar.</li>
            <li>Regenerar a história completa: custo integral.</li>
          </ul>
        </Card>
        <Card className="p-5">
          <RotateCcw className="size-5 text-brand-light" />
          <p className="mt-3 font-medium">Reembolso</p>
          <p className="mt-2 text-sm text-fg-muted">{REFUND_POLICY}</p>
          <Link href="/termos" className="mt-3 inline-block text-sm text-brand-light hover:underline">
            Ler os termos completos
          </Link>
        </Card>
      </div>
      <FaqList />
    </div>
  );
}
