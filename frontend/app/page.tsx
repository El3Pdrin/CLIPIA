import Link from "next/link";
import { ArrowRight, Check, Sparkles } from "lucide-react";
import { Art, type ArtVariant } from "@/components/landing/art";
import { LandingHeader, LandingLogo, PrimaryLink } from "@/components/landing/landing-ui";
import { DashboardMockup, DemoMockup, GlowPlanet, HeroMockup, Orb3D } from "@/components/landing/mockups";
import { PlanCards } from "@/components/landing/plan-cards";
import { FaqList } from "@/components/landing/faq-list";
import { BRAND } from "@/lib/config";

const FEATURES = [
  "Criação automática de clipes.",
  "Importação de vídeos.",
  "Geração de animações 3D.",
  "Projetos organizados em um só lugar.",
];

const INSPIRE: { art: ArtVariant; tag: string; title: string; text: string; href: string }[] = [
  { art: "podcast", tag: "Clipes virais", title: "Do podcast ao corte viral", text: "A IA encontra os melhores momentos e entrega cortes verticais prontos.", href: "/app/clips" },
  { art: "character", tag: "Animações 3D", title: "Personagens com vida própria", text: "Descreva a ideia e receba roteiro, cenas e narração em 3D.", href: "/app/stories" },
  { art: "environment", tag: "Criatividade com IA", title: "Mundos que só existiam na sua cabeça", text: "Cenários cinematográficos gerados a partir de um texto.", href: "/cadastro" },
];

function Eyebrow({ children }: { children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2 rounded-full border border-[#963FFF]/30 bg-[#25113D]/40 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-[#B77AFF]">
      <Sparkles className="size-3" />
      {children}
    </span>
  );
}

function SecondaryLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link
      href={href}
      className="inline-flex h-11 items-center justify-center gap-2 rounded-xl border border-white/10 bg-white/[0.03] px-6 text-sm font-semibold text-white transition-colors hover:border-[#963FFF]/60 hover:bg-[#25113D]/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#B77AFF]"
    >
      {children}
    </Link>
  );
}

function Container({ id, className = "", children }: { id?: string; className?: string; children: React.ReactNode }) {
  return (
    <section id={id} className={`mx-auto max-w-[1240px] scroll-mt-20 px-4 lg:px-8 ${className}`}>
      {children}
    </section>
  );
}

export default function LandingPage() {
  return (
    <div className="min-h-dvh overflow-x-clip bg-[#070609] text-white antialiased selection:bg-[#7628D9]/60">
      <LandingHeader />

      <main>
        {/* 1–3. Hero centralizado + esfera luminosa + mockup */}
        <section id="inicio" className="relative scroll-mt-20 overflow-hidden">
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_60%_40%_at_50%_0%,rgba(118,40,217,0.22),transparent)]" />
          <div className="relative mx-auto flex max-w-[1240px] flex-col items-center px-4 pt-16 text-center sm:pt-24 lg:px-8">
            <Eyebrow>Inteligência artificial para criadores</Eyebrow>
            <h1 className="mt-6 max-w-4xl text-balance text-4xl font-semibold leading-[1.05] tracking-tight sm:text-6xl lg:text-7xl">
              Transforme suas ideias em{" "}
              <span className="bg-gradient-to-r from-white via-[#D9BFFF] to-[#963FFF] bg-clip-text text-transparent">vídeos extraordinários.</span>
            </h1>
            <p className="mt-6 max-w-xl text-pretty text-base text-[#A5A0AA] sm:text-lg">
              Crie clipes automaticamente e transforme suas ideias em animações 3D com inteligência artificial.
            </p>
            <div className="mt-9 flex flex-col gap-3 sm:flex-row">
              <PrimaryLink href="/cadastro" className="h-11 px-6">
                Começar agora <ArrowRight className="size-4" />
              </PrimaryLink>
              <SecondaryLink href="/#ferramentas">Conhecer ferramentas</SecondaryLink>
            </div>
          </div>

          <div className="relative mt-14 sm:mt-20">
            <GlowPlanet className="top-0 h-full" />
            <div className="relative mx-auto max-w-[1100px] px-4 pt-[22vw] sm:pt-[16vw] lg:px-8 lg:pt-[170px]">
              <div className="absolute inset-x-[15%] top-[45%] h-1/2 rounded-full bg-[#7628D9]/30 blur-[100px]" aria-hidden="true" />
              <HeroMockup className="relative" />
            </div>
            <div className="pointer-events-none absolute inset-x-0 bottom-0 h-40 bg-gradient-to-t from-[#070609] to-transparent" />
          </div>
        </section>

        {/* 4. Demonstração do produto */}
        <Container id="sobre" className="pt-24 sm:pt-32">
          <div className="mx-auto max-w-2xl text-center">
            <Eyebrow>Conheça a plataforma</Eyebrow>
            <h2 className="mt-5 text-balance text-3xl font-semibold tracking-tight sm:text-5xl">Um estúdio completo, direto no navegador.</h2>
            <p className="mt-4 text-[#A5A0AA]">
              Ferramentas, projetos e gerações em um só painel. Acompanhe cada etapa enquanto a IA trabalha por você.
            </p>
          </div>
          <div className="relative mt-12">
            <div className="absolute inset-x-[10%] -top-10 h-40 rounded-full bg-[#7628D9]/20 blur-[90px]" aria-hidden="true" />
            <DemoMockup className="relative" />
          </div>
        </Container>

        {/* 5. Funcionalidades em duas colunas */}
        <Container id="ferramentas" className="pt-24 sm:pt-32">
          <span id="clips" className="block scroll-mt-20" />
          <span id="stories" className="block scroll-mt-20" />
          <div className="grid items-center gap-12 lg:grid-cols-[1fr_1.15fr]">
            <div>
              <Eyebrow>Funcionalidades</Eyebrow>
              <h2 className="mt-5 text-balance text-3xl font-semibold leading-tight tracking-tight sm:text-5xl">
                Ferramentas poderosas. Possibilidades ilimitadas.
              </h2>
              <p className="mt-5 max-w-md text-[#A5A0AA]">
                Tudo o que você precisa para transformar suas ideias em conteúdos audiovisuais com inteligência artificial.
              </p>
              <ul className="mt-8 space-y-4">
                {FEATURES.map((f) => (
                  <li key={f} className="flex items-center gap-3 text-[15px]">
                    <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-[#7628D9] to-[#963FFF] shadow-[0_0_16px_-2px_#963FFF]">
                      <Check className="size-3.5 text-white" />
                    </span>
                    {f}
                  </li>
                ))}
              </ul>
              <div className="mt-9 flex flex-wrap gap-3">
                <PrimaryLink href="/app/clips" className="px-5">Criar clipes</PrimaryLink>
                <SecondaryLink href="/app/stories">Criar vídeo 3D</SecondaryLink>
              </div>
            </div>

            <div className="relative overflow-hidden rounded-3xl border border-[#25113D] bg-gradient-to-br from-[#15101D] via-[#0D0912] to-[#070609] p-6 sm:p-8">
              <div className="pointer-events-none absolute -right-20 -top-20 size-80 rounded-full bg-[#7628D9]/30 blur-[90px]" />
              <div className="relative flex items-center justify-between">
                <div>
                  <p className="text-xs uppercase tracking-[0.14em] text-[#A5A0AA]">Gerando vídeo 3D</p>
                  <p className="mt-1 text-lg font-semibold">O Reino Perdido</p>
                </div>
                <span className="rounded-full border border-[#963FFF]/40 bg-[#25113D]/60 px-3 py-1 text-xs text-[#B77AFF]">Cena 4 de 6</span>
              </div>
              <Orb3D className="relative mx-auto my-4 w-full max-w-[380px] drop-shadow-[0_0_50px_rgba(150,63,255,0.45)]" />
              <div className="relative grid grid-cols-3 gap-3" aria-hidden="true">
                {(["fantasy", "creature", "city"] as ArtVariant[]).map((a, i) => (
                  <div key={a} className="overflow-hidden rounded-xl border border-[#25113D]">
                    <div className="aspect-video">
                      <Art variant={a} label={`Cena ${i + 1}`} />
                    </div>
                  </div>
                ))}
              </div>
              <div className="relative mt-4 h-1.5 overflow-hidden rounded-full bg-[#15101D]" aria-hidden="true">
                <div className="h-full w-2/3 rounded-full bg-gradient-to-r from-[#7628D9] to-[#B77AFF]" />
              </div>
            </div>
          </div>
        </Container>

        {/* 6. Planos e preços */}
        <Container id="precos" className="pt-24 sm:pt-32">
          <span id="pacotes" className="block scroll-mt-20" />
          <div className="mx-auto mb-12 max-w-2xl text-center">
            <Eyebrow>Planos</Eyebrow>
            <h2 className="mt-5 text-balance text-3xl font-semibold tracking-tight sm:text-5xl">Escolha seu plano e comece a criar.</h2>
            <p className="mt-4 text-[#A5A0AA]">Uma única carteira de créditos para clipes e vídeos 3D. Cancele quando quiser.</p>
          </div>
          <PlanCards />

          <div id="faq" className="mx-auto mt-20 max-w-3xl scroll-mt-20">
            <h3 className="mb-5 text-center text-xl font-semibold">Perguntas frequentes</h3>
            <FaqList />
          </div>
        </Container>

        {/* 7. Inspiração: três cards */}
        <Container id="inspiracao" className="pt-24 sm:pt-32">
          <div className="mx-auto mb-12 max-w-2xl text-center">
            <Eyebrow>Inspiração</Eyebrow>
            <h2 className="mt-5 text-balance text-3xl font-semibold tracking-tight sm:text-5xl">Inspire-se. Crie. Surpreenda.</h2>
          </div>
          <div className="grid gap-5 md:grid-cols-3">
            {INSPIRE.map((c) => (
              <Link
                key={c.tag}
                href={c.href}
                className="group relative block overflow-hidden rounded-3xl border border-[#25113D] bg-[#0D0912] transition-[border-color,box-shadow] duration-300 hover:border-[#7628D9]/70 hover:shadow-[0_0_50px_-14px_#963FFF] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#B77AFF]"
              >
                <div className="relative aspect-[4/5] overflow-hidden">
                  <div className="absolute inset-0 transition-transform duration-700 ease-out group-hover:scale-[1.05]">
                    <Art variant={c.art} label={c.title} />
                  </div>
                  <div className="absolute inset-0 bg-gradient-to-t from-[#070609] via-[#070609]/40 to-transparent" />
                  <div className="absolute inset-x-0 bottom-0 p-6">
                    <span className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#B77AFF]">{c.tag}</span>
                    <h3 className="mt-2 text-xl font-semibold leading-snug">{c.title}</h3>
                    <p className="mt-2 text-sm text-[#A5A0AA]">{c.text}</p>
                    <span className="mt-4 inline-flex items-center gap-1 text-sm font-medium text-white">
                      Explorar <ArrowRight className="size-4 transition-transform group-hover:translate-x-1" />
                    </span>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        </Container>

        {/* 8. Chamada final em duas colunas */}
        <Container className="py-24 sm:py-32">
          <div className="relative overflow-hidden rounded-[2rem] border border-[#25113D] bg-gradient-to-br from-[#15101D] via-[#0D0912] to-[#070609] p-8 sm:p-12">
            <div className="pointer-events-none absolute -bottom-32 right-0 h-80 w-2/3 rounded-full bg-[#7628D9]/25 blur-[110px]" />
            <div className="relative grid items-center gap-12 lg:grid-cols-[1fr_1.2fr]">
              <div>
                <h2 className="text-balance text-3xl font-semibold leading-tight tracking-tight sm:text-5xl">Transforme suas ideias em realidade.</h2>
                <p className="mt-5 max-w-md text-[#A5A0AA]">
                  Clipes automáticos e vídeos 3D com IA em uma única plataforma. Crie sua conta e comece hoje.
                </p>
                <div className="mt-8 flex max-w-md flex-col gap-3 rounded-2xl border border-[#25113D] bg-[#070609]/70 p-2 sm:flex-row sm:items-center">
                  <span className="flex-1 px-3 py-2 text-sm text-[#A5A0AA]">Comece com sua conta gratuita</span>
                  <PrimaryLink href="/cadastro" className="h-11 px-6">
                    Criar conta <ArrowRight className="size-4" />
                  </PrimaryLink>
                </div>
                <p className="mt-4 text-sm text-[#A5A0AA]">
                  Já tem conta?{" "}
                  <Link href="/login" className="font-medium text-[#B77AFF] hover:text-white">Entrar</Link>
                </p>
              </div>
              <div className="relative">
                <div className="absolute inset-6 rounded-3xl bg-[#963FFF]/25 blur-[70px]" aria-hidden="true" />
                <DashboardMockup className="relative" />
              </div>
            </div>
          </div>
        </Container>
      </main>

      {/* 9. Rodapé */}
      <footer className="border-t border-white/[0.06] bg-[#070609]">
        <div className="mx-auto grid max-w-[1240px] gap-8 px-4 py-12 sm:grid-cols-2 lg:grid-cols-4 lg:px-8">
          <div className="lg:col-span-2">
            <LandingLogo />
            <p className="mt-3 max-w-sm text-sm text-[#A5A0AA]">Clips virais e histórias animadas com inteligência artificial, em minutos.</p>
          </div>
          <div className="flex flex-col gap-2 text-sm">
            <span className="font-medium text-white">Produto</span>
            <Link href="/#clips" className="text-[#A5A0AA] transition-colors hover:text-[#B77AFF]">Criar Clipes</Link>
            <Link href="/#stories" className="text-[#A5A0AA] transition-colors hover:text-[#B77AFF]">Vídeo 3D</Link>
            <Link href="/#pacotes" className="text-[#A5A0AA] transition-colors hover:text-[#B77AFF]">Pacotes</Link>
          </div>
          <div className="flex flex-col gap-2 text-sm">
            <span className="font-medium text-white">Legal</span>
            <Link href="/termos" className="text-[#A5A0AA] transition-colors hover:text-[#B77AFF]">Termos de uso</Link>
            <Link href="/privacidade" className="text-[#A5A0AA] transition-colors hover:text-[#B77AFF]">Privacidade</Link>
            <Link href="/#faq" className="text-[#A5A0AA] transition-colors hover:text-[#B77AFF]">Política de reembolso</Link>
          </div>
        </div>
        <div className="border-t border-white/[0.06] py-6 text-center text-xs text-[#A5A0AA]">
          © {new Date().getFullYear()} {BRAND}. Todos os direitos reservados.
        </div>
      </footer>
    </div>
  );
}
