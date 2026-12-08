import type { Metadata } from "next";
import Link from "next/link";
import { LandingHeader, LandingLogo } from "@/components/landing/landing-ui";
import { PricingFull } from "@/components/pricing/pricing-plans";
import { BRAND } from "@/lib/config";

export const metadata: Metadata = {
  title: "Planos e preços",
  description: `Planos do ${BRAND} com créditos mensais acumulativos, plano anual com desconto e pacotes adicionais.`,
};

export default function PricingPage() {
  return (
    <div className="min-h-dvh overflow-x-clip bg-[#070609] text-white antialiased selection:bg-[#7628D9]/60">
      <LandingHeader />
      <main className="mx-auto max-w-[1400px] px-4 pb-24 pt-28 sm:pt-36 lg:px-8">
        <div className="mx-auto mb-12 max-w-2xl text-center">
          <h1 className="text-balance text-4xl font-semibold tracking-tight sm:text-5xl">Escolha o plano ideal para sua criatividade</h1>
          <p className="mt-4 text-[#A5A0AA]">
            Créditos mensais que se acumulam enquanto sua assinatura estiver ativa. Comece grátis e mude de plano quando quiser.
          </p>
        </div>
        <PricingFull />
      </main>
      <footer className="border-t border-white/[0.06] py-8">
        <div className="mx-auto flex max-w-[1240px] flex-col items-center justify-between gap-4 px-4 text-sm text-[#A5A0AA] sm:flex-row lg:px-8">
          <LandingLogo />
          <nav className="flex gap-5" aria-label="Rodapé">
            <Link href="/termos" className="hover:text-[#B77AFF]">Termos de uso</Link>
            <Link href="/privacidade" className="hover:text-[#B77AFF]">Privacidade</Link>
          </nav>
          <span>© {new Date().getFullYear()} {BRAND}</span>
        </div>
      </footer>
    </div>
  );
}
