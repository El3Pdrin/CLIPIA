"use client";
import * as React from "react";
import Link from "next/link";
import { ArrowRight, Check } from "lucide-react";
import { Art } from "@/components/landing/art";
import { Logo } from "@/components/logo";
import { PricingCards } from "@/components/pricing/pricing-plans";
import { Button } from "@/components/ui/button";
import { TOOLS } from "@/lib/onboarding";
import type { BillingCycle } from "@/lib/types";

/** Conclusão: entrada imediata no produto; os planos (dados reais da API) ficam logo abaixo, sem bloquear nada. */
export function Finished({ tools, onEnter }: { tools: string[]; onEnter: () => void }) {
  const [cycle, setCycle] = React.useState<BillingCycle>("monthly");
  const heading = React.useRef<HTMLHeadingElement>(null);
  React.useEffect(() => {
    window.scrollTo(0, 0);
    heading.current?.focus();
  }, []);
  const picks = TOOLS.filter((t) => tools.includes(t.value)).slice(0, 3);
  return (
    <main className="min-h-dvh pb-20">
      <section className="relative flex min-h-[78dvh] flex-col items-center justify-center overflow-hidden px-5 py-24 text-center">
        <div aria-hidden className="onboarding-scene absolute inset-0 opacity-60"><Art variant="environment" /></div>
        <div aria-hidden className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,rgba(8,8,8,0.88)_15%,rgba(8,8,8,0.55)_60%,#080808_100%)]" />
        <div aria-hidden className="absolute inset-x-0 bottom-0 h-1/2 bg-gradient-to-t from-bg to-transparent" />
        <Logo className="absolute left-6 top-6" />
        <div className="relative max-w-xl animate-fade-up">
          <span className="mx-auto flex size-14 animate-pop items-center justify-center rounded-full bg-brand text-on-brand"><Check className="size-7" strokeWidth={3} /></span>
          <h1 ref={heading} tabIndex={-1} className="mt-7 text-4xl font-semibold tracking-[-0.03em] outline-none sm:text-5xl">Tudo pronto para criar!</h1>
          <p className="mx-auto mt-4 max-w-md text-fg-muted">
            Sua experiência no CLIPIA está preparada. Agora é hora de transformar suas ideias em realidade.
          </p>
          <Button size="lg" className="mt-8 w-full sm:w-auto sm:px-10" onClick={onEnter}>Entrar no CLIPIA <ArrowRight /></Button>
          {picks.length > 0 && (
            <p className="mt-6 flex flex-wrap items-center justify-center gap-x-4 gap-y-2 text-sm text-fg-muted">
              Ou comece por:
              {picks.map((t) => (
                <Link key={t.value} href={t.href!} className="py-1 font-medium text-fg underline-offset-4 hover:text-brand hover:underline">{t.label}</Link>
              ))}
            </p>
          )}
        </div>
      </section>
      <section className="mx-auto max-w-7xl px-5 pt-8">
        <h2 className="text-center text-3xl font-semibold tracking-tight">Conheça os planos do CLIPIA</h2>
        <p className="mx-auto mb-8 mt-3 max-w-lg text-center text-sm text-fg-muted">
          Assinar é opcional. Você pode entrar agora com a conta gratuita e escolher um plano quando quiser.
        </p>
        <PricingCards cycle={cycle} onCycle={setCycle} hideFree />
        <div className="mt-10 text-center"><Button variant="outline" size="lg" onClick={onEnter}>Continuar com a conta gratuita</Button></div>
      </section>
    </main>
  );
}
