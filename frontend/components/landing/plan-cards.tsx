"use client";
/** Planos na landing: mesmos cards da página /precos (valores da API), com link para a comparação completa. */
import * as React from "react";
import Link from "next/link";
import { PricingCards } from "@/components/pricing/pricing-plans";
import type { BillingCycle } from "@/lib/types";

export function PlanCards() {
  const [cycle, setCycle] = React.useState<BillingCycle>("monthly");
  return (
    <div>
      <PricingCards cycle={cycle} onCycle={setCycle} />
      <p className="mt-8 text-center text-sm text-[#A5A0AA]">
        Compare todos os recursos, veja os pacotes adicionais e o consumo de cada ferramenta em{" "}
        <Link href="/precos" className="font-medium text-[#B77AFF] hover:text-white">
          Planos e preços
        </Link>
        .
      </p>
    </div>
  );
}
