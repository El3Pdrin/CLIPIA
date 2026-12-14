"use client";
import * as React from "react";
import Link from "next/link";
import { ArrowRight, Box, CalendarDays, Coins, FolderOpen, Lightbulb, Scissors, Sparkles, TvMinimalPlay, Wand2 } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";
import { ErrorAlert } from "@/components/api-error";
import { CountUp } from "@/components/count-up";
import { CreatePicker, CREATION_TOOLS, ToolCard } from "@/components/create-picker";
import { ProjectStatusBadge } from "@/components/status-badge";
import { projectHref } from "@/components/projects/project-card";
import { useMe } from "@/hooks/use-auth";
import { useWallet } from "@/hooks/use-credits";
import { WelcomeBonusBanner } from "@/components/auth/verify-email";
import { CreditAlertBanner } from "@/components/credits/credit-usage";
import { AccessBanner } from "@/components/credits/subscription-panel";
import { useMyStats, useProjects } from "@/hooks/use-projects";
import { useNotifications } from "@/hooks/use-misc";
import { useIdeas } from "@/hooks/use-youtube";
import { PROJECT_STATUS_GROUP } from "@/lib/constants";
import { formatDateTime, formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

const TYPE_LABEL: Record<string, string> = { clips: "AI Clips", stories: "AI Video 3D", youtube: "Estúdio YouTube" };

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Bom dia" : h < 18 ? "Boa tarde" : "Boa noite";
}

function SectionTitle({ title, href, cta }: { title: string; href?: string; cta?: string }) {
  return (
    <div className="mb-3 flex items-center justify-between gap-3">
      <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
      {href && <Link href={href} className="shrink-0 text-sm text-brand-light hover:underline">{cta}</Link>}
    </div>
  );
}

export default function DashboardPage() {
  const me = useMe();
  const stats = useMyStats();
  const recent = useProjects(undefined, 12);
  const notes = useNotifications(true, false);
  const ideas = useIdeas();
  const wallet = useWallet();
  const [picker, setPicker] = React.useState(false);
  const s = stats.data;
  const cards = [
    { icon: Coins, label: "Saldo de créditos", value: me.data?.balance, unit: me.data?.balance === 1 ? "crédito disponível" : "créditos disponíveis", href: "/app/creditos", cta: "Ver plano" },
    { icon: Scissors, label: "Clipes gerados", value: s?.clips_generated, unit: "cortes prontos", href: "/app/clips", cta: "Criar clipes" },
    { icon: Box, label: "Vídeos 3D criados", value: s?.stories_completed, unit: "vídeos concluídos", href: "/app/stories", cta: "Criar vídeo 3D" },
    {
      icon: TvMinimalPlay, label: "Vídeos para YouTube", value: s?.youtube_videos_completed,
      unit: s ? `${formatNumber(s.youtube_published)} publicado(s) · ${formatNumber(s.youtube_scheduled)} agendado(s)` : "vídeos produzidos",
      href: "/app/youtube", cta: "Abrir estúdio",
    },
  ];
  const error = me.error ?? stats.error;
  // Projetos em andamento primeiro; depois os mais recentes.
  const projects = [...(recent.data?.items ?? [])]
    .sort((a, b) => Number(PROJECT_STATUS_GROUP[b.status] === "andamento") - Number(PROJECT_STATUS_GROUP[a.status] === "andamento"))
    .slice(0, 6);
  const activity = (notes.data?.items ?? []).slice(0, 6);
  // Fontes de sugestões: hoje apenas as ideias salvas do Estúdio YouTube (dados reais).
  const sources = [
    {
      key: "youtube", label: "Estúdio YouTube", loading: ideas.isLoading, emptyHref: "/app/youtube/ideias",
      empty: "Salve ideias no Caçador de Ideias para vê-las aqui.",
      items: (ideas.data?.items ?? []).filter((i) => i.status === "saved").slice(0, 4)
        .map((i) => ({ id: i.id, title: i.title, meta: i.niche, href: `/app/youtube/produzir?ideia=${i.id}`, cta: "Produzir vídeo" })),
    },
  ];

  return (
    <div className="mx-auto max-w-6xl space-y-10">
      <header className="animate-fade-up">
        <p className="text-sm font-medium text-brand-light">{greeting()}, {me.data?.profile?.name?.split(" ")[0] ?? "criador"} 👋</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">O que vamos criar hoje?</h1>
      </header>

      <WelcomeBonusBanner credits={me.data?.welcome_pending} email={me.data?.email} />
      <CreditAlertBanner usage={wallet.data?.usage} />
      <AccessBanner />

      <section className="animate-fade-up relative overflow-hidden rounded-3xl border border-brand/25 bg-gradient-to-br from-brand/30 via-card to-card p-6 sm:p-10"
        style={{ "--i": 1 } as React.CSSProperties}>
        <div aria-hidden className="pointer-events-none absolute -right-20 -top-24 size-80 rounded-full bg-brand-2/20 blur-3xl" />
        <div className="relative flex flex-col gap-6 md:flex-row md:items-center md:justify-between">
          <div className="max-w-xl">
            <span className="inline-flex size-11 items-center justify-center rounded-2xl bg-gradient-to-br from-brand to-brand-2 shadow-lg shadow-brand/40">
              <Wand2 className="size-5 text-white" />
            </span>
            <h2 className="mt-4 text-2xl font-semibold tracking-tight sm:text-3xl">Sua próxima criação começa aqui.</h2>
            <p className="mt-2 text-fg-muted">Transforme suas ideias em conteúdo com inteligência artificial.</p>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row md:flex-col lg:flex-row">
            <Button size="lg" onClick={() => setPicker(true)}><Sparkles className="size-4" /> Começar uma criação</Button>
            <Button size="lg" variant="outline" asChild><Link href="/app/projetos"><FolderOpen className="size-4" /> Meus projetos</Link></Button>
          </div>
        </div>
      </section>
      <CreatePicker open={picker} onOpenChange={setPicker} />

      {error && <ErrorAlert error={error} />}

      <section aria-label="Estatísticas" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {cards.map((c, i) => (
          <Link key={c.label} href={c.href} style={{ "--i": i + 2 } as React.CSSProperties}
            className="lift animate-fade-up group flex flex-col rounded-2xl border border-line bg-card p-5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand">
            <span className="flex items-center gap-3">
              <span className="flex size-10 items-center justify-center rounded-xl bg-brand/15 ring-1 ring-brand/25">
                <c.icon className="size-5 text-brand-light" />
              </span>
              <span className="text-sm font-medium text-fg-muted">{c.label}</span>
            </span>
            {c.value === undefined ? <Skeleton className="mt-4 h-9 w-24" /> : (
              <span className="mt-4 text-3xl font-semibold tracking-tight text-fg"><CountUp value={c.value} /></span>
            )}
            <span className="mt-1 truncate text-xs text-fg-muted">{c.unit}</span>
            <span className="mt-4 flex items-center gap-1 text-sm font-medium text-brand-light">
              {c.cta} <ArrowRight className="size-4 transition-transform duration-200 group-hover:translate-x-0.5" />
            </span>
          </Link>
        ))}
      </section>

      <section>
        <SectionTitle title="Suas ferramentas" />
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 2xl:grid-cols-4">
          {CREATION_TOOLS.map((t, i) => (
            <div key={t.key} className="animate-fade-up min-w-0" style={{ "--i": i } as React.CSSProperties}>
              <ToolCard tool={t} compact />
            </div>
          ))}
        </div>
      </section>

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-3">
        <section className="min-w-0 lg:col-span-2">
          <SectionTitle title="Projetos recentes" href="/app/projetos" cta="Ver todos" />
          {recent.isLoading ? (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">{[0, 1, 2, 3].map((k) => <Skeleton key={k} className="h-20" />)}</div>
          ) : recent.error ? <ErrorAlert error={recent.error} /> : !projects.length ? (
            <div className="rounded-2xl border border-dashed border-line p-8 text-center">
              <p className="text-sm text-fg-muted">Você ainda não tem projetos.</p>
              <Button className="mt-3" size="sm" onClick={() => setPicker(true)}><Sparkles className="size-4" /> Começar uma criação</Button>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {projects.map((p, i) => {
                const running = PROJECT_STATUS_GROUP[p.status] === "andamento";
                return (
                  <Link key={p.id} href={projectHref(p)} style={{ "--i": i } as React.CSSProperties}
                    className="lift animate-fade-up group flex items-center gap-3 rounded-2xl border border-line bg-card p-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand">
                    <span className="relative flex aspect-video w-24 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-bg2 ring-1 ring-line">
                      {p.thumbnail_url
                        ? <img src={p.thumbnail_url} alt="" loading="lazy" className="size-full object-cover" /> // eslint-disable-line @next/next/no-img-element
                        : <Sparkles className="size-5 text-fg-muted" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{p.title}</span>
                      <span className="block truncate text-xs text-fg-muted">{TYPE_LABEL[p.type] ?? p.type} · {formatDateTime(p.updated_at)}</span>
                      <span className="mt-1.5 flex items-center justify-between gap-2">
                        <ProjectStatusBadge status={p.status} />
                        <span className="text-xs font-medium text-brand-light opacity-80 transition-opacity group-hover:opacity-100">{running ? "Continuar" : "Ver"} →</span>
                      </span>
                    </span>
                  </Link>
                );
              })}
            </div>
          )}
        </section>

        <section className="min-w-0">
          <SectionTitle title="Atividade recente" href="/app/notificacoes" cta="Ver tudo" />
          <div className="rounded-2xl border border-line bg-card p-2">
            {notes.isLoading ? <div className="space-y-2 p-2">{[0, 1, 2].map((k) => <Skeleton key={k} className="h-10" />)}</div>
              : notes.error ? <ErrorAlert error={notes.error} />
              : !activity.length ? <p className="p-6 text-center text-sm text-fg-muted">Sem atividade recente. Suas notificações aparecem aqui.</p>
              : activity.map((n, i) => {
                const body = (
                  <>
                    <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", n.read_at ? "bg-line" : "bg-brand-light")} />
                    <span className="min-w-0">
                      <span className="block truncate text-sm">{n.title}</span>
                      <span className="block text-xs text-fg-muted">{formatDateTime(n.created_at)}</span>
                    </span>
                  </>
                );
                const cls = "animate-fade-up flex gap-3 rounded-xl p-2.5 transition-colors";
                return n.link
                  ? <Link key={n.id} href={n.link} style={{ "--i": i } as React.CSSProperties} className={cn(cls, "hover:bg-card-2")}>{body}</Link>
                  : <div key={n.id} style={{ "--i": i } as React.CSSProperties} className={cls}>{body}</div>;
              })}
          </div>
        </section>
      </div>

      <section>
        <SectionTitle title="Sugestões de conteúdo" />
        <div className="space-y-5">
          {sources.map((src) => (
            <div key={src.key}>
              <div className="mb-2 flex items-center justify-between gap-3">
                <p className="text-xs font-semibold uppercase tracking-wider text-fg-muted">Ideias salvas · {src.label}</p>
                <Link href={src.emptyHref} className="text-xs text-brand-light hover:underline">Buscar ideias</Link>
              </div>
              {src.loading ? <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">{[0, 1, 2, 3].map((k) => <Skeleton key={k} className="h-24" />)}</div>
                : !src.items.length ? (
                  <Link href={src.emptyHref} className="lift flex items-center gap-3 rounded-2xl border border-dashed border-line p-5 text-sm text-fg-muted">
                    <Lightbulb className="size-5 shrink-0 text-brand-light" /> {src.empty}
                  </Link>
                ) : (
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                    {src.items.map((it, i) => (
                      <Link key={it.id} href={it.href} style={{ "--i": i } as React.CSSProperties}
                        className="lift animate-fade-up flex min-w-0 flex-col rounded-2xl border border-line bg-card p-4">
                        <Lightbulb className="size-4 text-brand-light" />
                        <span className="mt-2 line-clamp-2 text-sm font-medium">{it.title}</span>
                        {it.meta && <span className="mt-1 truncate text-xs text-fg-muted">{it.meta}</span>}
                        <span className="mt-auto pt-3 text-xs font-medium text-brand-light">{it.cta} →</span>
                      </Link>
                    ))}
                  </div>
                )}
            </div>
          ))}
        </div>
      </section>

      <Link href="/app/calendario" className="lift flex items-center justify-between gap-3 rounded-2xl border border-line bg-card p-4 text-sm">
        <span className="flex items-center gap-3"><CalendarDays className="size-5 shrink-0 text-brand-light" /> Veja suas publicações no Calendário de Publicações</span>
        <ArrowRight className="size-4 shrink-0 text-fg-muted" />
      </Link>
    </div>
  );
}
