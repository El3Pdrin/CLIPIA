"use client";
/** Planos, comparação, pacotes adicionais e FAQ de preços. Todos os valores vêm da API (nada fixo no front). */
import * as React from "react";
import Link from "next/link";
import { Check, Clock } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { BillingToggle } from "@/components/pricing/billing-toggle";
import { useFreePlan, usePackages, usePlans, usePricing } from "@/hooks/use-credits";
import { FALLBACK_PACKAGES, TOOL_LABELS, TOOL_ORDER } from "@/lib/constants";
import { REFUND_POLICY } from "@/lib/faq";
import { formatBRL, formatCredits, formatNumber } from "@/lib/format";
import type { BillingCycle, FreePlan, Plan } from "@/lib/types";
import { cn } from "@/lib/utils";

const CARD = "relative flex flex-col rounded-[20px] border p-6 transition-[transform,border-color,box-shadow] duration-300 hover:-translate-y-0.5";

function planHref(id: string, cycle: BillingCycle) {
  return `/app/creditos?plano=${id}&ciclo=${cycle}`;
}

function Feature({ children, pending }: { children: React.ReactNode; pending?: boolean }) {
  return (
    <li className={cn("flex items-start gap-3", pending ? "text-fg-muted" : "text-white/90")}>
      <span
        className={cn(
          "mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full ring-1",
          pending ? "bg-white/[0.03] ring-white/10" : "bg-brand/10 ring-brand/40",
        )}
      >
        {pending ? <Clock className="size-3 text-fg-muted" /> : <Check className="size-3 text-brand" />}
      </span>
      <span>
        {children}
        {pending && <span className="ml-1 text-[11px] uppercase tracking-wide text-fg-muted/80">(em breve)</span>}
      </span>
    </li>
  );
}

function CtaLink({ href, highlight, children }: { href: string; highlight?: boolean; children: React.ReactNode }) {
  return (
    <Link
      href={href}
      className={cn(
        "mt-7 inline-flex h-11 items-center justify-center rounded-xl text-sm font-semibold transition-[filter,background-color] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand",
        highlight
          ? "bg-brand text-on-brand hover:bg-brand-2"
          : "border border-line bg-card text-white hover:border-[#3a3a3a]",
      )}
    >
      {children}
    </Link>
  );
}

function FreeCard({ plan }: { plan: FreePlan }) {
  return (
    <div className={cn(CARD, "border-line bg-bg2 hover:border-[#3a3a3a]")}>
      <p className="text-[17px] font-semibold text-white">{plan.name}</p>
      <p className="mt-4 flex flex-wrap items-baseline gap-x-1">
        <span className="whitespace-nowrap text-4xl font-semibold tracking-[-0.035em] text-white xl:text-[30px]">{plan.price_label}</span>
      </p>
      <p className="mt-1 text-sm text-fg-muted">{formatCredits(plan.welcome_credits)} de boas-vindas, uma única vez</p>
      <div className="my-6 h-px bg-gradient-to-r from-transparent via-line to-transparent" />
      <ul className="flex-1 space-y-3 text-sm">
        {plan.features.map((f) => <Feature key={f}>{f}</Feature>)}
        {plan.pending.map((f) => <Feature key={f} pending>{f}</Feature>)}
      </ul>
      <CtaLink href="/cadastro">Criar conta grátis</CtaLink>
    </div>
  );
}

function PlanCard({ plan, cycle }: { plan: Plan; cycle: BillingCycle }) {
  const annual = cycle === "annual" && !!plan.annual_price_cents;
  const hl = !!plan.recommended;
  return (
    <div
      className={cn(
        CARD,
        hl
          ? "border-brand/60 bg-card-2 shadow-[0_24px_60px_-30px_rgba(0,0,0,0.9)]"
          : "border-line bg-bg2 hover:border-[#3a3a3a]",
      )}
    >
      {hl && (
        <span className="absolute -top-3 left-1/2 -translate-x-1/2 whitespace-nowrap rounded-full bg-brand px-3 py-1 text-[11px] font-semibold text-on-brand">
          Recomendado
        </span>
      )}
      <p className="text-[17px] font-semibold text-white">{plan.name}</p>
      <p className="mt-4 flex flex-wrap items-baseline gap-x-1">
        <span className="whitespace-nowrap text-4xl font-semibold tracking-[-0.035em] text-white xl:text-[30px]">
          {annual ? plan.annual_monthly_equivalent_label : plan.price_label}
        </span>
        <span className="text-sm text-fg-muted">/mês</span>
      </p>
      <p className="mt-1 min-h-10 text-sm text-fg-muted">
        {annual ? (
          <>
            {plan.annual_price_label} cobrados por ano ·{" "}
            <span className="text-emerald-300">economize {formatBRL(plan.annual_savings_cents ?? 0)}</span>
          </>
        ) : (
          <>cobrança mensal</>
        )}
      </p>
      <p className="mt-2 text-sm font-medium text-white">{formatCredits(plan.monthly_credits)} por mês</p>
      <div className="my-6 h-px bg-gradient-to-r from-transparent via-line to-transparent" />
      <ul className="flex-1 space-y-3 text-sm">
        {plan.features.map((f) => <Feature key={f}>{f}</Feature>)}
        {(plan.pending ?? []).map((f) => <Feature key={f} pending>{f}</Feature>)}
      </ul>
      <CtaLink href={planHref(plan.id, cycle)} highlight={hl}>
        Assinar {plan.name}
      </CtaLink>
    </div>
  );
}

/** `hideFree`: só os planos pagos (para quem já tem conta gratuita). */
export function PricingCards({ cycle, onCycle, hideFree }: { cycle: BillingCycle; onCycle: (c: BillingCycle) => void; hideFree?: boolean }) {
  const cols = hideFree ? "xl:grid-cols-4" : "xl:grid-cols-5";
  const plans = usePlans();
  const free = useFreePlan();
  const discount = Math.round(plans.data?.find((p) => p.annual_discount_percent)?.annual_discount_percent ?? 15);
  return (
    <div>
      <BillingToggle value={cycle} onChange={onCycle} discount={discount} className="mb-10" />
      {plans.isLoading || free.isLoading ? (
        <div className={cn("grid gap-5 md:grid-cols-2", cols)}>
          {Array.from({ length: hideFree ? 4 : 5 }).map((_, i) => (
            <Skeleton key={i} className="h-[460px] rounded-[20px]" />
          ))}
        </div>
      ) : plans.isError || !plans.data?.length ? (
        <p className="rounded-2xl border border-line bg-bg2 p-6 text-center text-sm text-fg-muted">
          Não foi possível carregar os planos agora. Tente novamente em instantes.
        </p>
      ) : (
        <div className={cn("grid items-stretch gap-5 pt-3 md:grid-cols-2", cols)}>
          {!hideFree && free.data && <FreeCard plan={free.data} />}
          {plans.data.map((p) => <PlanCard key={p.id} plan={p} cycle={cycle} />)}
        </div>
      )}
    </div>
  );
}

function ComparisonTable({ cycle }: { cycle: BillingCycle }) {
  const plans = usePlans();
  const free = useFreePlan();
  if (!plans.data?.length) return null;
  const rows: { label: string; free: string; get: (p: Plan) => string }[] = [
    {
      label: cycle === "annual" ? "Preço (equivalente mensal)" : "Preço mensal",
      free: "Grátis",
      get: (p) => (cycle === "annual" && p.annual_monthly_equivalent_label ? p.annual_monthly_equivalent_label : p.price_label),
    },
    { label: "Cobrança anual", free: "—", get: (p) => p.annual_price_label ?? "—" },
    { label: "Créditos", free: `${free.data?.welcome_credits ?? 0} (uma vez)`, get: (p) => `${formatNumber(p.monthly_credits)} / mês` },
    {
      label: "Custo por crédito (mensal)",
      free: "—",
      get: (p) => formatBRL(Math.round(p.price_per_credit_cents)),
    },
    { label: "Créditos acumulam", free: "—", get: () => "Sim, enquanto ativo" },
    { label: "Pacotes adicionais", free: "—", get: () => "Disponíveis" },
    // Ferramentas liberadas por plano (definidas no backend; planos antigos incluem todas).
    ...TOOL_ORDER.map((t) => ({
      label: TOOL_LABELS[t],
      free: free.data?.tools?.includes(t) ? "Incluído" : "—",
      // AI Video Factory ainda não existe: nunca anunciar como disponível.
      get: (p: Plan) => (p.legacy || p.tools?.includes(t) ? (t === "factory" ? "Em breve" : "Incluído") : "—"),
    })),
  ];
  return (
    <div className="overflow-x-auto rounded-[20px] border border-line bg-bg2">
      <table className="w-full min-w-[720px] text-sm">
        <caption className="sr-only">Comparação de planos</caption>
        <thead>
          <tr className="border-b border-line text-left">
            <th scope="col" className="p-4 font-medium text-fg-muted">Recurso</th>
            <th scope="col" className="p-4 font-semibold text-white">{free.data?.name ?? "Gratuito"}</th>
            {plans.data.map((p) => (
              <th key={p.id} scope="col" className={cn("p-4 font-semibold", p.recommended ? "text-brand" : "text-white")}>
                {p.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label} className="border-b border-line/60 last:border-0">
              <th scope="row" className="p-4 text-left font-normal text-fg-muted">{r.label}</th>
              <td className="p-4 text-white/90">{r.free}</td>
              {plans.data.map((p) => (
                <td key={p.id} className="p-4 text-white/90">{r.get(p)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AddonPackages() {
  const packages = usePackages();
  const pkgs = !packages.isError && packages.data?.length ? packages.data : FALLBACK_PACKAGES;
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {pkgs.map((k) => (
        <div key={k.id} className="rounded-2xl border border-line bg-bg2 p-5">
          <p className="text-sm font-medium text-brand">{k.name}</p>
          <p className="mt-2 text-2xl font-semibold text-white">{formatCredits(k.credits)}</p>
          <p className="mt-1 text-sm text-white/90">{k.price_label}</p>
          <p className="mt-1 text-xs text-fg-muted">{formatBRL(Math.round(k.price_per_credit_cents))} por crédito</p>
        </div>
      ))}
    </div>
  );
}

function ConsumptionTable() {
  const pricing = usePricing();
  const c = pricing.data?.clips;
  const y = pricing.data?.youtube;
  const sub = pricing.data?.subtitles;
  if (!c || !y) return null;
  const rows: [string, string][] = [
    ["AI Clips · análise do vídeo", `${formatCredits(c.per_source_minute)}/min${c.minimum ? ` (mínimo ${formatCredits(c.minimum)})` : ""}`],
    ["AI Clips · geração de corte", `${formatCredits(c.per_cut ?? 0)}/corte`],
    ["AI Clips · legendas automáticas", `${formatCredits(c.captions_per_minute ?? 0)}/min de corte`],
    ["AI Clips · legendas personalizadas", `+${formatCredits(c.custom_captions_per_cut ?? 0)}/corte`],
    ["AI Clips · redimensionamento", `${formatCredits(c.resize_per_cut ?? 0)}/corte`],
    ["AI Clips · exportação simples", "Grátis"],
    ["Roteiro com IA", formatCredits(y.script)],
    ["Título e descrição", formatCredits(y.metadata)],
    ["Thumbnail com IA", formatCredits(y.thumbnail)],
    ["Narração com IA", `${formatCredits(y.voice_per_minute)}/min`],
    ["Imagem com IA", formatCredits(y.image_scene)],
    ...(sub
      ? ([
          ["Legendas", `${formatCredits(sub.per_minute)}/min`],
          ["Tradução de legendas", `${formatCredits(sub.translation_per_minute)}/min`],
        ] as [string, string][])
      : []),
    ["AI Video 3D", "Variável: orçamento exibido antes de gerar"],
  ];
  return (
    <div className="overflow-hidden rounded-[20px] border border-line bg-bg2">
      <table className="w-full text-sm">
        <caption className="sr-only">Consumo de créditos por ferramenta</caption>
        <tbody>
          {rows.map(([k, v]) => (
            <tr key={k} className="border-b border-line/60 last:border-0">
              <th scope="row" className="p-3.5 text-left font-normal text-fg-muted">{k}</th>
              <td className="p-3.5 text-right text-white/90">{v}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const PRICING_FAQ: { q: string; a: string }[] = [
  {
    q: "Os créditos do plano acumulam?",
    a: "Sim. Os créditos mensais entram todo mês e se somam ao saldo enquanto a assinatura estiver ativa. São consumidos primeiro os créditos que vencem antes.",
  },
  {
    q: "Como funciona o plano anual?",
    a: "Você paga o ano de uma vez com 15% de desconto, e os créditos são liberados mês a mês, na mesma quantidade do plano mensal.",
  },
  {
    q: "O que acontece se eu cancelar?",
    a: "Não há novas cobranças. Seu plano segue ativo até o fim do período pago e nenhum crédito novo é liberado depois disso. A regra de validade do saldo acumulado é exibida antes de você confirmar o cancelamento.",
  },
  {
    q: "Para que servem os pacotes adicionais?",
    a: "Para assinantes que precisam de mais créditos no mês. Eles são creditados somente após a confirmação do pagamento e aparecem separados no extrato.",
  },
  {
    q: "Como sei quanto vou gastar?",
    a: "Toda ferramenta mostra o orçamento em créditos antes de começar. No AI Video 3D o valor aprovado é o máximo: se o custo real for menor, a diferença volta para o seu saldo.",
  },
  { q: "Qual é a política de reembolso?", a: REFUND_POLICY },
];

export function PricingFaq() {
  return (
    <Accordion type="single" collapsible className="w-full">
      {PRICING_FAQ.map((f, i) => (
        <AccordionItem key={i} value={`p${i}`}>
          <AccordionTrigger>{f.q}</AccordionTrigger>
          <AccordionContent>{f.a}</AccordionContent>
        </AccordionItem>
      ))}
    </Accordion>
  );
}

/** Página completa de preços. */
export function PricingFull() {
  const [cycle, setCycle] = React.useState<BillingCycle>("monthly");
  return (
    <div className="space-y-24">
      <PricingCards cycle={cycle} onCycle={setCycle} />
      <section aria-labelledby="comparar">
        <h2 id="comparar" className="mb-6 text-center text-2xl font-semibold">Compare os planos</h2>
        <ComparisonTable cycle={cycle} />
      </section>
      <section aria-labelledby="adicionais">
        <h2 id="adicionais" className="text-center text-2xl font-semibold">Pacotes adicionais</h2>
        <p className="mx-auto mb-6 mt-2 max-w-xl text-center text-sm text-fg-muted">
          Para assinantes que precisam de mais créditos. Liberados após a confirmação do pagamento.
        </p>
        <AddonPackages />
      </section>
      <section aria-labelledby="consumo">
        <h2 id="consumo" className="mb-6 text-center text-2xl font-semibold">Quanto cada ferramenta consome</h2>
        <div className="mx-auto max-w-3xl">
          <ConsumptionTable />
        </div>
      </section>
      <section aria-labelledby="faq-precos" className="mx-auto max-w-3xl">
        <h2 id="faq-precos" className="mb-5 text-center text-2xl font-semibold">Perguntas frequentes</h2>
        <PricingFaq />
      </section>
    </div>
  );
}
