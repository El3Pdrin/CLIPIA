"use client";
import Link from "next/link";
import {
  AlertTriangle,
  BarChart3,
  Bell,
  CalendarClock,
  CheckCircle2,
  Clapperboard,
  Clock,
  Coins,
  Eye,
  FileText,
  Image as ImageIcon,
  Lightbulb,
  Loader2,
  Plus,
  Tv,
  Upload,
  Users,
  Video,
} from "lucide-react";
import { ErrorAlert } from "@/components/api-error";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { useYoutubeOverview } from "@/hooks/use-youtube";
import { formatDateTime, formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

const PUB_STATUS: Record<string, string> = {
  draft: "Rascunho",
  in_review: "Em revisão",
  awaiting_approval: "Aguardando aprovação",
  approved: "Aprovado",
  scheduled: "Agendado",
  preparing: "Preparando",
  uploading: "Enviando",
  published: "Publicado",
  failed: "Falhou",
  cancelled: "Cancelado",
};
const PROJECT_STATUS: Record<string, string> = {
  draft: "Rascunho",
  processing: "Processando",
  script_ready: "Roteiro pronto",
  ready: "Pronto",
  completed: "Concluído",
  failed: "Falhou",
};

function Stat({ icon: Icon, label, value, hint, tone }: {
  icon: React.ComponentType<{ className?: string }>;
  label: string;
  value: string | undefined;
  hint?: string;
  tone?: "warn";
}) {
  return (
    <div className="rounded-2xl border border-line-soft bg-card p-5">
      <div className="flex items-center gap-2 text-xs font-medium text-fg-muted">
        <Icon className={cn("size-4", tone === "warn" ? "text-amber-400" : "text-fg-subtle")} />
        {label}
      </div>
      {value === undefined ? (
        <Skeleton className="mt-2 h-8 w-16" />
      ) : (
        <p className="mt-2 text-[28px] leading-none font-semibold tabular-nums tracking-tight">{value}</p>
      )}
      {hint && <p className="mt-0.5 text-[11px] text-fg-muted">{hint}</p>}
    </div>
  );
}

function Panel({ icon: Icon, title, empty, children, count }: {
  icon: React.ComponentType<{ className?: string }>;
  title: string;
  empty: string;
  count: number | undefined;
  children: React.ReactNode;
}) {
  return (
    <section className="flex flex-col rounded-2xl border border-line bg-card">
      <h2 className="flex items-center gap-2 border-b border-line px-4 py-3 text-sm font-semibold">
        <Icon className="size-4 text-fg-muted" />
        {title}
      </h2>
      <div className="flex-1 p-2">
        {count === undefined ? (
          <div className="space-y-2 p-2">
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
          </div>
        ) : count === 0 ? (
          <p className="px-2 py-6 text-center text-sm text-fg-muted">{empty}</p>
        ) : (
          <ul className="divide-y divide-line">{children}</ul>
        )}
      </div>
    </section>
  );
}

function Row({ title, meta, href, right }: { title: string; meta?: string; href?: string; right?: React.ReactNode }) {
  const body = (
    <>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm">{title}</p>
        {meta && <p className="truncate text-xs text-fg-muted">{meta}</p>}
      </div>
      {right}
    </>
  );
  return (
    <li>
      {href ? (
        <Link href={href} className="flex items-center gap-3 rounded-lg px-2 py-2 hover:bg-bg/50">{body}</Link>
      ) : (
        <div className="flex items-center gap-3 px-2 py-2">{body}</div>
      )}
    </li>
  );
}

const SHORTCUTS: { icon: React.ComponentType<{ className?: string }>; label: string; href: string; hint: string }[] = [
  { icon: Lightbulb, label: "Encontrar ideias", href: "/app/youtube/ideias", hint: "Caçador de Ideias" },
  { icon: FileText, label: "Criar roteiro", href: "/app/youtube/produzir", hint: "Nova produção começa pelo roteiro" },
  { icon: Clapperboard, label: "Produzir vídeo", href: "/app/youtube/produzir", hint: "Central de produção" },
  { icon: ImageIcon, label: "Criar thumbnail", href: "/app/youtube/produzir", hint: "Aba Thumbnail da produção" },
  { icon: Tv, label: "Conectar canal", href: "/app/youtube/canais", hint: "Meus Canais" },
  { icon: BarChart3, label: "Analytics", href: "/app/youtube/analytics", hint: "Desempenho dos canais" },
];

export default function YoutubeOverviewPage() {
  const q = useYoutubeOverview();
  const d = q.data;
  const s = d?.stats;
  const num = (v: number | undefined) => (v === undefined ? undefined : formatNumber(v));
  const metric = (v: number | null | undefined) => (v === undefined ? undefined : v === null ? "—" : formatNumber(v));

  return (
    <div>
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="page-title">Estúdio YouTube</h1>
          <p className="mt-1 max-w-2xl text-sm text-fg-muted">
            Gerencie seus canais, encontre ideias e produza vídeos com inteligência artificial.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline" className="gap-2">
            <Link href="/app/youtube/canais"><Tv className="size-4" /> Conectar Canal</Link>
          </Button>
          <Button asChild className="gap-2">
            <Link href="/app/youtube/produzir"><Plus className="size-4" /> Novo Vídeo</Link>
          </Button>
        </div>
      </div>

      {q.error && <ErrorAlert error={q.error} className="mt-6" />}

      {s && s.channels_connected === 0 && (
        <section className="mt-6 flex flex-col gap-4 rounded-2xl border border-brand/30 bg-card-2 p-5 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="flex items-center gap-2 font-semibold"><Tv className="size-4 text-brand-light" /> Conecte seu canal do YouTube</h2>
            <p className="mt-1 max-w-2xl text-sm text-fg-muted">
              Com o canal conectado, a CLIPIA mostra visualizações e inscritos reais, publica vídeos (sempre com a sua confirmação) e acompanha o Analytics.
              A conexão é feita pelo Google: a CLIPIA nunca pede a sua senha. Você já pode buscar ideias e produzir vídeos sem conectar.
            </p>
          </div>
          <Button asChild className="shrink-0 gap-2"><Link href="/app/youtube/canais"><Tv className="size-4" /> Conectar YouTube</Link></Button>
        </section>
      )}

      <div className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <Stat icon={Tv} label="Canais conectados" value={num(s?.channels_connected)}
          hint={s?.channels_attention ? `${s.channels_attention} precisando de atenção` : undefined} />
        <Stat icon={Video} label="Vídeos produzidos" value={num(s?.videos_produced)} />
        <Stat icon={CheckCircle2} label="Vídeos publicados" value={num(s?.videos_published)} />
        <Stat icon={Clock} label="Aguardando publicação" value={num(s?.awaiting_publication)} />
        <Stat icon={Loader2} label="Produções em andamento" value={num(s?.productions_in_progress)} />
        <Stat icon={AlertTriangle} label="Produções com falha" value={num(s?.productions_failed)} tone={s?.productions_failed ? "warn" : undefined} />
        <Stat icon={Eye} label="Visualizações totais" value={metric(s?.total_views)}
          hint={s && s.total_views === null ? "Conecte um canal para ver" : "Dados do YouTube"} />
        <Stat icon={Users} label="Inscritos totais" value={metric(s?.total_subscribers)}
          hint={s && s.total_subscribers === null ? "Conecte um canal para ver" : "Dados do YouTube"} />
        <Stat icon={Coins} label="Créditos usados no Estúdio" value={num(s?.credits_used)} />
      </div>

      <section className="mt-8" aria-labelledby="atalhos">
        <h2 id="atalhos" className="section-title">Atalhos</h2>
        <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {SHORTCUTS.map((a) => (
            <Link key={a.label} href={a.href}
              className="lift group flex flex-col items-start gap-3 rounded-2xl border border-line bg-card p-4 transition-colors hover:border-[#3a3a3a] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand">
              <span className="flex size-10 items-center justify-center rounded-[10px] bg-card-2 text-brand transition-colors group-hover:bg-brand group-hover:text-on-brand"><a.icon className="size-5" /></span>
              <span className="text-sm font-medium">{a.label}</span>
              <span className="text-[11px] text-fg-muted">{a.hint}</span>
            </Link>
          ))}
        </div>
      </section>

      <div className="mt-8 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Panel icon={Clapperboard} title="Últimas produções" empty="Nenhuma produção ainda." count={d?.recent_productions.length}>
          {d?.recent_productions.map((p) => (
            <Row key={p.id} title={p.title} meta={`${PROJECT_STATUS[p.status] ?? p.status} · ${formatDateTime(p.updated_at)}`} />
          ))}
        </Panel>
        <Panel icon={Upload} title="Últimas publicações" empty="Nenhum vídeo publicado pela CLIPIA." count={d?.recent_publications.length}>
          {d?.recent_publications.map((p) => (
            <Row key={p.id} title={p.title} meta={formatDateTime(p.published_at)}
              right={p.youtube_video_id ? (
                <a href={`https://www.youtube.com/watch?v=${p.youtube_video_id}`} target="_blank" rel="noopener noreferrer"
                  className="shrink-0 text-xs font-medium text-brand-light hover:underline">Abrir</a>
              ) : undefined} />
          ))}
        </Panel>
        <Panel icon={CalendarClock} title="Próximos agendamentos" empty="Nenhum agendamento." count={d?.upcoming_schedules.length}>
          {d?.upcoming_schedules.map((p) => (
            <Row key={p.id} title={p.title} meta={`${PUB_STATUS[p.status] ?? p.status} · ${formatDateTime(p.scheduled_at)}`} />
          ))}
        </Panel>
        <Panel icon={Lightbulb} title="Ideias salvas" empty="Nenhuma ideia salva." count={d?.saved_ideas.length}>
          {d?.saved_ideas.map((i) => (
            <Row key={i.id} title={i.title} meta={[i.niche, formatDateTime(i.created_at)].filter(Boolean).join(" · ")} href="/app/youtube/ideias" />
          ))}
        </Panel>
        <Panel icon={Loader2} title="Tarefas em andamento" empty="Nenhuma tarefa em andamento." count={d?.tasks_in_progress.length}>
          {d?.tasks_in_progress.map((t) => (
            <li key={t.id} className="space-y-1.5 px-2 py-2">
              <p className="truncate text-sm">{t.stage}</p>
              <Progress value={t.progress} />
            </li>
          ))}
        </Panel>
        <Panel icon={Bell} title="Notificações importantes" empty="Nada pendente." count={d?.notifications.length}>
          {d?.notifications.map((n) => (
            <Row key={n.id} title={n.title} meta={n.body || formatDateTime(n.created_at)} href={n.link ?? undefined} />
          ))}
        </Panel>
      </div>
    </div>
  );
}
