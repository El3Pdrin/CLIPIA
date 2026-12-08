/** Mockups ilustrativos da plataforma (somente visual, sem funcionalidade). Exclusivos da landing page. */
import {
  Bell,
  Box,
  Clapperboard,
  Coins,
  FolderOpen,
  LayoutDashboard,
  Library,
  Play,
  PlaySquare,
  Plus,
  Scissors,
  Search,
  Sparkles,
  Upload,
  Wand2,
} from "lucide-react";
import { Art, type ArtVariant } from "@/components/landing/art";
import { cn } from "@/lib/utils";

function WindowChrome({ url, className, children }: { url: string; className?: string; children: React.ReactNode }) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        "overflow-hidden rounded-2xl border border-[#25113D] bg-[#0D0912] shadow-[0_40px_120px_-30px_rgba(118,40,217,0.55)] ring-1 ring-white/[0.03]",
        className,
      )}
    >
      <div className="flex items-center gap-2 border-b border-[#25113D] bg-[#070609] px-4 py-2.5">
        <span className="size-2.5 rounded-full bg-[#25113D]" />
        <span className="size-2.5 rounded-full bg-[#25113D]" />
        <span className="size-2.5 rounded-full bg-[#25113D]" />
        <span className="mx-auto hidden w-1/3 truncate rounded-md bg-[#15101D] px-3 py-1 text-center text-[10px] text-[#A5A0AA] sm:block">{url}</span>
      </div>
      {children}
    </div>
  );
}

const SIDE = [
  { icon: LayoutDashboard, label: "Dashboard" },
  { icon: Clapperboard, label: "Criar Clipes", active: true },
  { icon: Box, label: "Criar Vídeo 3D" },
  { icon: PlaySquare, label: "Estúdio YouTube" },
  { icon: FolderOpen, label: "Meus Projetos" },
  { icon: Library, label: "Biblioteca" },
];

function Sidebar() {
  return (
    <div className="hidden w-44 shrink-0 flex-col gap-1 border-r border-[#25113D] bg-[#070609] p-3 md:flex">
      <div className="mb-3 flex items-center gap-2 px-2 text-xs font-semibold text-white">
        <span className="flex size-5 items-center justify-center rounded-md bg-gradient-to-br from-[#7628D9] to-[#963FFF]">
          <Sparkles className="size-3" />
        </span>
        CLIPIA
      </div>
      {SIDE.map((s) => (
        <div
          key={s.label}
          className={cn(
            "flex items-center gap-2 rounded-lg px-2 py-1.5 text-[11px]",
            s.active ? "bg-gradient-to-r from-[#7628D9]/35 to-transparent text-white" : "text-[#A5A0AA]",
          )}
        >
          <s.icon className={cn("size-3.5", s.active && "text-[#B77AFF]")} />
          {s.label}
        </div>
      ))}
    </div>
  );
}

function Topbar() {
  return (
    <div className="flex items-center gap-3 border-b border-[#25113D] px-4 py-2.5">
      <div className="flex flex-1 items-center gap-2 rounded-lg bg-[#15101D] px-2.5 py-1.5 text-[10px] text-[#A5A0AA]">
        <Search className="size-3" /> Buscar projetos
      </div>
      <div className="flex items-center gap-1.5 rounded-lg border border-[#25113D] px-2 py-1 text-[10px] text-white">
        <Coins className="size-3 text-[#B77AFF]" /> 1.250
      </div>
      <Bell className="size-3.5 text-[#A5A0AA]" />
      <span className="size-5 rounded-full bg-gradient-to-br from-[#7628D9] to-[#B77AFF]" />
    </div>
  );
}

function Thumb({ art, title, meta, progress, score }: { art: ArtVariant; title: string; meta: string; progress?: number; score?: string }) {
  return (
    <div className="min-w-0">
      <div className="relative aspect-[9/14] overflow-hidden rounded-lg border border-[#25113D]">
        <Art variant={art} label={title} />
        {score && (
          <span className="absolute left-1.5 top-1.5 rounded-full bg-[#070609]/80 px-1.5 py-0.5 text-[9px] font-semibold text-[#B77AFF]">{score}</span>
        )}
        <span className="absolute bottom-1.5 right-1.5 flex size-5 items-center justify-center rounded-full bg-white/90 text-[#070609]">
          <Play className="size-2.5 fill-current" />
        </span>
        {progress !== undefined && (
          <div className="absolute inset-x-1.5 bottom-8 h-1 overflow-hidden rounded-full bg-[#070609]/70">
            <div className="h-full rounded-full bg-gradient-to-r from-[#7628D9] to-[#B77AFF]" style={{ width: `${progress}%` }} />
          </div>
        )}
      </div>
      <p className="mt-1.5 truncate text-[10px] font-medium text-white">{title}</p>
      <p className="truncate text-[9px] text-[#A5A0AA]">{meta}</p>
    </div>
  );
}

/** Tela principal: criação de clipes com cortes gerados. */
export function HeroMockup({ className }: { className?: string }) {
  return (
    <WindowChrome url="clipia.app/app/clips" className={className}>
      <div className="flex">
        <Sidebar />
        <div className="min-w-0 flex-1">
          <Topbar />
          <div className="grid gap-4 p-4 lg:grid-cols-[1.3fr_1fr]">
            <div className="min-w-0">
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-[13px] font-semibold text-white">Cortes da Live de GTA RP</p>
                  <p className="text-[10px] text-[#A5A0AA]">1h 42min · 6 cortes sugeridos pela IA</p>
                </div>
                <span className="rounded-lg bg-gradient-to-r from-[#7628D9] to-[#963FFF] px-2.5 py-1 text-[10px] font-semibold text-white">Exportar</span>
              </div>
              <div className="mt-3 relative aspect-video overflow-hidden rounded-xl border border-[#25113D]">
                <Art variant="live" label="Pré-visualização" />
                <div className="absolute inset-x-3 bottom-3 flex items-center gap-2">
                  <span className="flex size-6 items-center justify-center rounded-full bg-white text-[#070609]">
                    <Play className="size-3 fill-current" />
                  </span>
                  <div className="h-1 flex-1 rounded-full bg-white/20">
                    <div className="h-full w-2/5 rounded-full bg-[#B77AFF]" />
                  </div>
                  <span className="text-[9px] text-white">00:41</span>
                </div>
              </div>
              <div className="mt-3 flex h-8 items-end gap-[3px]">
                {Array.from({ length: 48 }).map((_, i) => (
                  <span
                    key={i}
                    className={cn("flex-1 rounded-sm", i > 14 && i < 24 ? "bg-[#963FFF]" : "bg-[#25113D]")}
                    style={{ height: `${30 + ((i * 37) % 70)}%` }}
                  />
                ))}
              </div>
            </div>
            <div className="hidden min-w-0 grid-cols-3 gap-2.5 sm:grid lg:grid-cols-3">
              <Thumb art="short" title="A virada no final" meta="0:38 · 9:16" score="98" />
              <Thumb art="podcast" title="Reação do chat" meta="0:52 · 9:16" score="94" />
              <Thumb art="creative" title="Momento épico" meta="Gerando…" progress={68} />
              <Thumb art="city" title="Perseguição" meta="0:45 · 9:16" score="91" />
              <Thumb art="robot" title="Plot twist" meta="0:29 · 9:16" score="88" />
              <Thumb art="story" title="Melhor jogada" meta="Na fila" progress={12} />
            </div>
          </div>
        </div>
      </div>
    </WindowChrome>
  );
}

const TOOLS = [
  { icon: Scissors, label: "Criar Clipes", desc: "Cortes automáticos" },
  { icon: Box, label: "Vídeo 3D", desc: "Roteiro e animação" },
  { icon: Upload, label: "Importar", desc: "Upload, YouTube, Twitch" },
  { icon: Wand2, label: "Legendas", desc: "Estilos animados" },
];

/** Demonstração: ferramentas, projetos e gerações em andamento. */
export function DemoMockup({ className }: { className?: string }) {
  return (
    <WindowChrome url="clipia.app/app" className={className}>
      <div className="flex">
        <Sidebar />
        <div className="min-w-0 flex-1">
          <Topbar />
          <div className="space-y-4 p-4">
            <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
              {TOOLS.map((t) => (
                <div key={t.label} className="rounded-xl border border-[#25113D] bg-gradient-to-br from-[#25113D]/60 to-[#0D0912] p-3">
                  <t.icon className="size-4 text-[#B77AFF]" />
                  <p className="mt-2 text-[11px] font-semibold text-white">{t.label}</p>
                  <p className="text-[9px] text-[#A5A0AA]">{t.desc}</p>
                </div>
              ))}
            </div>
            <div className="grid gap-4 lg:grid-cols-[1.6fr_1fr]">
              <div>
                <p className="mb-2 text-[11px] font-semibold text-white">Projetos recentes</p>
                <div className="grid grid-cols-3 gap-2.5">
                  {(
                    [
                      ["fantasy", "O Reino Perdido", "Vídeo 3D · 1 min"],
                      ["podcast", "Podcast ep. 42", "8 clipes"],
                      ["character", "Herói Neon", "Vídeo 3D · 30 s"],
                    ] as [ArtVariant, string, string][]
                  ).map(([art, title, meta]) => (
                    <div key={title} className="min-w-0">
                      <div className="aspect-video overflow-hidden rounded-lg border border-[#25113D]">
                        <Art variant={art} label={title} />
                      </div>
                      <p className="mt-1.5 truncate text-[10px] font-medium text-white">{title}</p>
                      <p className="truncate text-[9px] text-[#A5A0AA]">{meta}</p>
                    </div>
                  ))}
                </div>
              </div>
              <div className="rounded-xl border border-[#25113D] bg-[#070609] p-3">
                <p className="text-[11px] font-semibold text-white">Gerações em andamento</p>
                {[
                  ["Renderizando cenas", 72],
                  ["Narração com IA", 45],
                  ["Detectando melhores momentos", 90],
                ].map(([label, v]) => (
                  <div key={label as string} className="mt-3">
                    <div className="flex justify-between text-[9px] text-[#A5A0AA]">
                      <span>{label}</span>
                      <span className="text-[#B77AFF]">{v}%</span>
                    </div>
                    <div className="mt-1 h-1.5 rounded-full bg-[#15101D]">
                      <div className="h-full rounded-full bg-gradient-to-r from-[#7628D9] to-[#B77AFF]" style={{ width: `${v}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </WindowChrome>
  );
}

/** Dashboard com navegação superior (CTA final). */
export function DashboardMockup({ className }: { className?: string }) {
  return (
    <WindowChrome url="clipia.app/app/projetos" className={className}>
      <div className="flex items-center gap-4 border-b border-[#25113D] px-4 py-2.5 text-[10px]">
        <span className="flex items-center gap-1.5 font-semibold text-white">
          <span className="flex size-4 items-center justify-center rounded bg-gradient-to-br from-[#7628D9] to-[#963FFF]">
            <Sparkles className="size-2.5" />
          </span>
          CLIPIA
        </span>
        <span className="text-white">Projetos</span>
        <span className="text-[#A5A0AA]">Biblioteca</span>
        <span className="hidden text-[#A5A0AA] sm:inline">Comunidade</span>
        <span className="ml-auto flex items-center gap-1 rounded-lg bg-gradient-to-r from-[#7628D9] to-[#963FFF] px-2 py-1 font-semibold text-white">
          <Plus className="size-3" /> Novo projeto
        </span>
      </div>
      <div className="grid grid-cols-3 gap-2.5 p-4">
        {[
          ["Saldo", "1.250"],
          ["Clipes gerados", "184"],
          ["Vídeos 3D", "27"],
        ].map(([l, v]) => (
          <div key={l} className="rounded-xl border border-[#25113D] bg-[#15101D]/60 p-2.5">
            <p className="text-[9px] text-[#A5A0AA]">{l}</p>
            <p className="mt-0.5 text-sm font-semibold text-white">{v}</p>
          </div>
        ))}
      </div>
      <div className="grid grid-cols-2 gap-2.5 px-4 pb-4 sm:grid-cols-3">
        {(
          [
            ["environment", "Cidade Flutuante", "Concluído"],
            ["creature", "Criatura da Floresta", "Renderizando"],
            ["short", "Cortes do Podcast", "6 clipes"],
            ["robot", "Robô Explorador", "Roteiro pronto"],
            ["live", "Live de Sexta", "Processando"],
            ["fantasy", "Lenda Antiga", "Concluído"],
          ] as [ArtVariant, string, string][]
        ).map(([art, title, meta], i) => (
          <div key={title} className={cn("min-w-0", i > 3 && "hidden sm:block")}>
            <div className="aspect-video overflow-hidden rounded-lg border border-[#25113D]">
              <Art variant={art} label={title} />
            </div>
            <p className="mt-1.5 truncate text-[10px] font-medium text-white">{title}</p>
            <p className="truncate text-[9px] text-[#A5A0AA]">{meta}</p>
          </div>
        ))}
      </div>
    </WindowChrome>
  );
}

/** Esfera luminosa: apenas a parte superior aparece, com arco roxo na borda. */
export function GlowPlanet({ className }: { className?: string }) {
  return (
    <div aria-hidden="true" className={cn("pointer-events-none absolute inset-x-0", className)}>
      <div className="absolute left-1/2 top-0 h-[60%] w-[70%] -translate-x-1/2 rounded-full bg-[#7628D9]/25 blur-[120px]" />
      <div
        className="absolute left-1/2 top-[18%] aspect-square w-[180%] -translate-x-1/2 rounded-full sm:w-[150%] lg:w-[118%]"
        style={{
          background: "radial-gradient(circle at 50% 0%, #25113D 0%, #0D0912 22%, #070609 48%)",
          boxShadow:
            "0 0 0 1px rgba(183,122,255,0.55), 0 -2px 24px 2px rgba(150,63,255,0.85), 0 -30px 120px 10px rgba(118,40,217,0.55), inset 0 30px 80px -20px rgba(183,122,255,0.55), inset 0 2px 6px rgba(255,255,255,0.35)",
        }}
      />
      <div className="absolute left-1/2 top-[18%] h-px w-[40%] -translate-x-1/2 bg-gradient-to-r from-transparent via-white to-transparent opacity-80 blur-[1px]" />
    </div>
  );
}

/** Composição 3D roxa (orbe com anéis) para a seção de funcionalidades. */
export function Orb3D({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 400 400" className={className} aria-hidden="true">
      <defs>
        <radialGradient id="orb-core" cx="38%" cy="32%" r="70%">
          <stop offset="0%" stopColor="#E9D9FF" />
          <stop offset="18%" stopColor="#B77AFF" />
          <stop offset="55%" stopColor="#7628D9" />
          <stop offset="100%" stopColor="#1A0A2E" />
        </radialGradient>
        <radialGradient id="orb-glow" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#963FFF" stopOpacity="0.55" />
          <stop offset="100%" stopColor="#963FFF" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="ring" x1="0" x2="1">
          <stop offset="0%" stopColor="#B77AFF" stopOpacity="0" />
          <stop offset="50%" stopColor="#B77AFF" />
          <stop offset="100%" stopColor="#7628D9" stopOpacity="0.2" />
        </linearGradient>
      </defs>
      <circle cx="200" cy="200" r="190" fill="url(#orb-glow)" />
      <ellipse cx="200" cy="215" rx="170" ry="42" fill="none" stroke="url(#ring)" strokeWidth="2" transform="rotate(-14 200 215)" opacity="0.6" />
      <circle cx="200" cy="200" r="96" fill="url(#orb-core)" />
      <ellipse cx="172" cy="160" rx="34" ry="20" fill="#fff" opacity="0.22" transform="rotate(-30 172 160)" />
      <path d="M 40 238 A 170 42 -14 0 0 362 160" fill="none" stroke="url(#ring)" strokeWidth="3" transform="rotate(0)" />
      <ellipse cx="200" cy="200" rx="140" ry="140" fill="none" stroke="#B77AFF" strokeOpacity="0.12" strokeDasharray="2 8" />
      <circle cx="326" cy="132" r="7" fill="#B77AFF" />
      <circle cx="80" cy="270" r="4" fill="#963FFF" />
      <circle cx="300" cy="300" r="3" fill="#fff" opacity="0.7" />
    </svg>
  );
}
