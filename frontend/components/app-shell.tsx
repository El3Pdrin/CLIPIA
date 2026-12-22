"use client";
import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  Bell,
  Box,
  CalendarDays,
  Clapperboard,
  Coins,
  Crown,
  Factory,
  FolderOpen,
  Globe,
  HelpCircle,
  History,
  LayoutDashboard,
  Library,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  PlaySquare,
  Settings,
  Shield,
  User as UserIcon,
  Users,
  CheckCheck,
} from "lucide-react";
import { Logo } from "@/components/logo";
import { RealtimeProvider, useRealtime } from "@/components/realtime-provider";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useLogout, useMe } from "@/hooks/use-auth";
import { useMarkNotification, useNotifications } from "@/hooks/use-misc";
import { useMyStats } from "@/hooks/use-projects";
import { useAccess } from "@/hooks/use-credits";
import { Lock as LockIcon } from "lucide-react";
import { ApiError } from "@/lib/api";
import { formatCredits, formatDateTime, formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Me, ToolKey } from "@/lib/types";

export type NavItem = {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  section?: string;
  /** Regra de item ativo personalizada (ex.: abas por query string). */
  match?: (pathname: string, search: URLSearchParams) => boolean;
  /** Recurso ainda não disponível: exibido sem link, com selo "Em breve". */
  soon?: boolean;
  /** Ferramenta exigida pelo plano (apenas indicação visual; o backend bloqueia as operações). */
  tool?: ToolKey;
};

export function profileHref(me: Me | null) {
  const username = me?.profile?.username;
  return username ? `/app/comunidade/perfil/${username}` : "/app/configuracoes";
}

export function buildAppNav(): NavItem[] {
  return [
    { href: "/app", label: "Dashboard", icon: LayoutDashboard, section: "Início" },
    { href: "/app/clips", label: "AI Clips", icon: Clapperboard, section: "Criar", tool: "clips" },
    { href: "/app/stories", label: "AI Video 3D", icon: Box, section: "Criar", tool: "stories" },
    { href: "/app/youtube", label: "Estúdio YouTube", icon: PlaySquare, section: "Criar", tool: "youtube_basic" },
    // Ainda sem implementação própria: sinalizada como "Em breve" (Produções em Lote segue no Estúdio YouTube).
    { href: "#", label: "AI Video Factory", icon: Factory, section: "Criar", soon: true },
    { href: "/app/projetos", label: "Meus Projetos", icon: FolderOpen, section: "Organizar" },
    { href: "/app/biblioteca", label: "Biblioteca", icon: Library, section: "Organizar" },
    { href: "/app/calendario", label: "Calendário", icon: CalendarDays, section: "Organizar" },
    { href: "/app/personagens", label: "Personagens", icon: Users, section: "Organizar", tool: "characters" },
    { href: "/app/comunidade", label: "Comunidade", icon: Globe, section: "Comunidade" },
    { href: "/app/creditos", label: "Créditos e Plano", icon: Crown, section: "Conta" },
    { href: "/app/configuracoes", label: "Configurações", icon: Settings, section: "Conta" },
  ];
}

function isActive(pathname: string, href: string, root: string) {
  return href === root ? pathname === root : pathname === href || pathname.startsWith(`${href}/`);
}

function NavLinks({ items, root, onNavigate, search, collapsed }: {
  items: NavItem[];
  root: string;
  onNavigate?: () => void;
  search: URLSearchParams;
  collapsed?: boolean;
}) {
  const pathname = usePathname() ?? "";
  const access = useAccess().data;
  const locked = (t?: ToolKey) => !!(t && access?.enforced && !access.tools.includes(t));
  return (
    <>
      {items.map((it, i) => {
        const active = !it.soon && (it.match ? it.match(pathname, search) : isActive(pathname, it.href, root));
        const Icon = it.icon;
        const header = it.section && it.section !== items[i - 1]?.section;
        const cls = cn(
          "group relative flex items-center gap-3 rounded-[10px] py-2.5 text-sm transition-colors duration-200",
          collapsed ? "justify-center px-0" : "px-3",
          active
            ? "bg-card-2 font-medium text-fg"
            : "text-fg-muted hover:bg-card hover:text-fg",
        );
        const tip = collapsed && (
          <span role="tooltip" className="pointer-events-none absolute left-full top-1/2 z-50 ml-3 -translate-y-1/2 whitespace-nowrap rounded-lg border border-line bg-card-2 px-2.5 py-1 text-xs text-fg opacity-0 shadow-xl shadow-black/40 transition-opacity duration-150 group-hover:opacity-100 group-focus-visible:opacity-100">
            {it.label}
          </span>
        );
        return (
          <React.Fragment key={it.label}>
            {header && (collapsed
              ? i > 0 && <span className="mx-auto my-2 block h-px w-6 bg-line" aria-hidden />
              : <p className={cn("px-3 pb-1.5 text-[11px] font-medium text-fg-subtle", i > 0 && "pt-5")}>{it.section}</p>
            )}
            {it.soon ? (
              <span className={cn(cls, "cursor-not-allowed text-fg-muted/70 hover:bg-transparent hover:text-fg-muted/70")} aria-disabled="true"
                title={`${it.label}: em breve`}>
                <Icon className="size-[18px] shrink-0" />
                {!collapsed && <span className="truncate">{it.label}</span>}
                {!collapsed && <span className="ml-auto shrink-0 whitespace-nowrap rounded-full bg-card px-1.5 py-0.5 text-[10px] ring-1 ring-line">Em breve</span>}
                {collapsed && (
                  <span role="tooltip" className="pointer-events-none absolute left-full top-1/2 z-50 ml-3 -translate-y-1/2 whitespace-nowrap rounded-lg border border-line bg-card-2 px-2.5 py-1 text-xs text-fg opacity-0 shadow-xl shadow-black/40 transition-opacity duration-150 group-hover:opacity-100">
                    {it.label} · em breve
                  </span>
                )}
              </span>
            ) : (
              <Link href={it.href} onClick={onNavigate} aria-current={active ? "page" : undefined} aria-label={collapsed ? it.label : undefined}
                className={cn(cls, "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-light/60")}>
                <span aria-hidden className={cn("absolute left-0 top-1/2 h-5 w-[3px] -translate-y-1/2 rounded-r-full bg-brand transition-all duration-300",
                  active ? "opacity-100" : "scale-y-0 opacity-0")} />
                <Icon className={cn("size-[18px] shrink-0", active ? "text-brand" : "")} />
                {!collapsed && <span className="truncate">{it.label}</span>}
                {!collapsed && locked(it.tool) && (
                  <LockIcon className="ml-auto size-3.5 shrink-0 text-fg-muted/70" aria-label="Não incluído no seu plano" />
                )}
                {tip}
              </Link>
            )}
          </React.Fragment>
        );
      })}
    </>
  );
}

function NavLinksWithSearch(props: Omit<React.ComponentProps<typeof NavLinks>, "search">) {
  const search = useSearchParams();
  return <NavLinks {...props} search={search ?? new URLSearchParams()} />;
}

export function SidebarNav({
  items,
  root,
  footer,
  onNavigate,
  collapsed,
  onToggle,
}: {
  items: NavItem[];
  root: string;
  footer?: React.ReactNode;
  onNavigate?: () => void;
  collapsed?: boolean;
  onToggle?: () => void;
}) {
  return (
    <div className="flex h-full flex-col">
      <div className={cn("flex h-16 items-center", collapsed ? "justify-center px-2" : "justify-between px-5")}>
        {!collapsed && <Logo href={root} />}
        {onToggle && (
          <button type="button" onClick={onToggle} aria-label={collapsed ? "Expandir menu" : "Recolher menu"} title={collapsed ? "Expandir menu" : "Recolher menu"}
            className="rounded-lg p-1.5 text-fg-muted transition-colors hover:bg-card hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-light/60">
            {collapsed ? <PanelLeftOpen className="size-4" /> : <PanelLeftClose className="size-4" />}
          </button>
        )}
      </div>
      <nav className={cn("flex flex-1 flex-col gap-0.5 py-2", collapsed ? "overflow-visible px-2" : "overflow-y-auto px-3 [scrollbar-width:none]")} aria-label="Navegação principal">
        <React.Suspense fallback={<NavLinks items={items} root={root} onNavigate={onNavigate} search={new URLSearchParams()} collapsed={collapsed} />}>
          <NavLinksWithSearch items={items} root={root} onNavigate={onNavigate} collapsed={collapsed} />
        </React.Suspense>
      </nav>
      {footer && <div className={cn("border-t border-line-soft", collapsed ? "p-2" : "p-3")}>{footer}</div>}
    </div>
  );
}

function NotificationsBell({ me }: { me: Me }) {
  const { state } = useRealtime();
  const { data } = useNotifications(true, state !== "open");
  const mark = useMarkNotification();
  const router = useRouter();
  const unread = data?.unread ?? me.unread_notifications;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" aria-label={`Notificações (${unread} não lidas)`} className="relative">
          <Bell />
          {unread > 0 && (
            <span className="absolute right-1.5 top-1.5 flex min-w-4 items-center justify-center rounded-full bg-brand px-1 text-[10px] font-bold text-on-brand">
              {unread > 99 ? "99+" : unread}
            </span>
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-80">
        <div className="flex items-center justify-between px-2.5 py-2">
          <span className="text-sm font-medium">Notificações</span>
          {unread > 0 && (
            <button className="flex items-center gap-1 text-xs text-brand-light hover:underline" onClick={() => mark.mutate("all")}>
              <CheckCheck className="size-3" /> Marcar todas como lidas
            </button>
          )}
        </div>
        <DropdownMenuSeparator />
        <div className="max-h-80 overflow-y-auto">
          {!data?.items.length && <p className="px-3 py-6 text-center text-sm text-fg-muted">Nenhuma notificação por aqui.</p>}
          {data?.items.map((n) => (
            <DropdownMenuItem
              key={n.id}
              className="flex-col items-start gap-0.5"
              onSelect={() => {
                if (!n.read_at) mark.mutate(n.id);
                if (n.link) router.push(n.link);
              }}
            >
              <span className="flex w-full items-center gap-2">
                {!n.read_at && <span className="size-2 rounded-full bg-brand" aria-label="Não lida" />}
                <span className="font-medium">{n.title}</span>
              </span>
              <span className="text-xs text-fg-muted">{n.body}</span>
              <span className="text-[10px] text-fg-muted/70">{formatDateTime(n.created_at)}</span>
            </DropdownMenuItem>
          ))}
        </div>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild className="justify-center text-sm text-brand-light">
          <Link href="/app/notificacoes">Ver todas as notificações</Link>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function UserMenu({ me }: { me: Me }) {
  const logout = useLogout();
  const initials = (me.profile?.name || me.email).slice(0, 2).toUpperCase();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button className="flex size-9 items-center justify-center overflow-hidden rounded-full bg-brand text-xs font-bold text-on-brand ring-2 ring-line" aria-label="Menu do usuário">
          {me.profile?.avatar_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={me.profile.avatar_url} alt="" className="size-full object-cover" />
          ) : (
            initials
          )}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuLabel>
          <span className="block text-sm text-fg">{me.profile?.name}</span>
          <span className="block truncate">{me.email}</span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <Link href={profileHref(me)}>
            <UserIcon /> Meu perfil
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem asChild>
          <Link href="/app/configuracoes">
            <Settings /> Configurações
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem asChild>
          <Link href="/app/personagens">
            <Users /> Personagens
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem asChild>
          <Link href="/app/historico">
            <History /> Histórico de créditos
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem asChild>
          <Link href="/app/ajuda">
            <HelpCircle /> Ajuda
          </Link>
        </DropdownMenuItem>
        {me.role === "admin" && (
          <DropdownMenuItem asChild>
            <Link href="/admin">
              <Shield /> Painel admin
            </Link>
          </DropdownMenuItem>
        )}
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => logout.mutate()}>
          <LogOut /> Sair
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function SidebarFooter({ me, onNavigate, collapsed }: { me: Me; onNavigate?: () => void; collapsed?: boolean }) {
  const stats = useMyStats();
  const initials = (me.profile?.name || me.email).slice(0, 2).toUpperCase();
  if (collapsed) {
    return (
      <Link href="/app/creditos" title={formatCredits(me.balance)} aria-label={`Saldo: ${formatCredits(me.balance)}`}
        className="flex flex-col items-center gap-1 rounded-xl py-2 text-[11px] font-semibold text-fg transition-colors hover:bg-card">
        <Coins className="size-4 text-brand-light" />
        {formatNumber(me.balance)}
      </Link>
    );
  }
  return (
    <div className="space-y-3">
      <div className="rounded-xl border border-line-soft bg-card p-3.5">
        <div className="flex items-center justify-between text-xs text-fg-muted">
          <span>Saldo</span>
          {me.reserved > 0 && <span>{formatNumber(me.reserved)} reservados</span>}
        </div>
        <p className="mt-1 flex items-center gap-1.5 text-xl font-semibold tabular-nums">
          <Coins className="size-4 text-brand-light" /> {formatNumber(me.balance)}
          <span className="text-xs font-normal text-fg-muted">{me.balance === 1 ? "crédito" : "créditos"}</span>
        </p>
        <p className="mt-1 text-xs text-fg-muted">
          Consumo (30 dias): {stats.data ? formatNumber(stats.data.credits_consumed_30d) : "—"}
        </p>
        <Button asChild size="sm" className="mt-3 w-full">
          <Link href="/app/creditos" onClick={onNavigate}>
            <Crown /> Fazer upgrade
          </Link>
        </Button>
      </div>
      <Link href="/app/configuracoes" onClick={onNavigate} className="flex items-center gap-3 rounded-xl px-2 py-1.5 transition-colors hover:bg-card">
        <span className="flex size-8 shrink-0 items-center justify-center overflow-hidden rounded-full bg-brand text-xs font-bold text-on-brand">
          {me.profile?.avatar_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={me.profile.avatar_url} alt="" className="size-full object-cover" />
          ) : (
            initials
          )}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{me.profile?.name}</span>
          <span className="block text-xs text-fg-muted">Perfil e configurações</span>
        </span>
      </Link>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { data: me, isLoading, error } = useMe();
  const router = useRouter();
  const [open, setOpen] = React.useState(false);
  const [collapsed, setCollapsed] = React.useState(false);
  React.useEffect(() => {
    // preferência do usuário guardada no navegador (somente visual)
    if (localStorage.getItem("clipia.sidebar") === "collapsed") setCollapsed(true); // eslint-disable-line react-hooks/set-state-in-effect
  }, []);
  const toggle = () => setCollapsed((c) => {
    localStorage.setItem("clipia.sidebar", c ? "expanded" : "collapsed");
    return !c;
  });

  React.useEffect(() => {
    if (error instanceof ApiError && error.status === 401) router.replace("/login");
  }, [error, router]);

  // Conta nova: passa pelo onboarding e volta para onde ia. Contas antigas nunca vêm com este sinal.
  const onboarding = !!me?.onboarding_pending;
  React.useEffect(() => {
    if (!onboarding) return;
    const here = window.location.pathname + window.location.search;
    router.replace(here === "/app" ? "/boas-vindas" : `/boas-vindas?next=${encodeURIComponent(here)}`);
  }, [onboarding, router]);

  if (isLoading || !me || onboarding) {
    return (
      <div className="flex min-h-dvh">
        <div className="hidden w-[272px] border-r border-line-soft bg-bg-alt p-4 lg:block">
          <Skeleton className="h-8 w-32" />
          <div className="mt-8 space-y-3">
            {Array.from({ length: 8 }).map((_, i) => (
              <Skeleton key={i} className="h-9 w-full" />
            ))}
          </div>
        </div>
        <div className="flex-1 p-6">
          {error && !(error instanceof ApiError && error.status === 401) ? (
            <p className="text-sm text-red-300">Não foi possível carregar sua conta. Verifique se o servidor está disponível.</p>
          ) : (
            <Skeleton className="h-40 w-full" />
          )}
        </div>
      </div>
    );
  }

  const nav = buildAppNav();
  const items: NavItem[] = me.role === "admin" ? [...nav, { href: "/admin", label: "Admin", icon: Shield, section: "Conta" }] : nav;

  return (
    <RealtimeProvider>
    <div className="flex min-h-dvh bg-bg">
      <aside className={cn("sticky top-0 z-40 hidden h-dvh shrink-0 border-r border-line-soft bg-bg-alt transition-[width] duration-300 ease-[var(--ease-out-soft)] lg:block",
        collapsed ? "w-[72px]" : "w-[272px]")}>
        <SidebarNav items={items} root="/app" collapsed={collapsed} onToggle={toggle} footer={<SidebarFooter me={me} collapsed={collapsed} />} />
      </aside>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent side="left" className="lg:hidden">
          <DialogTitle className="sr-only">Menu</DialogTitle>
          <SidebarNav items={items} root="/app" footer={<SidebarFooter me={me} onNavigate={() => setOpen(false)} />} onNavigate={() => setOpen(false)} />
        </DialogContent>
      </Dialog>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-line-soft bg-bg/85 px-4 backdrop-blur-xl lg:px-8">
          <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setOpen(true)} aria-label="Abrir menu">
            <Menu />
          </Button>
          <div className="flex-1" />
          <Link
            href="/app/creditos"
            className="flex h-9 items-center gap-2 rounded-[10px] border border-line bg-card px-3 text-sm transition-colors hover:border-[#3a3a3a] hover:bg-card-2"
            title={me.reserved ? `${formatNumber(me.reserved)} reservados` : undefined}
          >
            <Coins className="size-4 text-brand-light" />
            <span className="font-semibold" data-testid="balance">{formatNumber(me.balance)}</span>
            <span className="hidden text-fg-muted sm:inline">créditos</span>
          </Link>
          <Button asChild size="sm" className="hidden h-9 rounded-[10px] px-4 text-[13px] sm:inline-flex">
            <Link href="/app/creditos">Comprar</Link>
          </Button>
          <NotificationsBell me={me} />
          <UserMenu me={me} />
        </header>
        <main className="relative flex-1 px-4 py-6 lg:px-8 lg:py-8">
          <div className="relative mx-auto max-w-7xl">{children}</div>
        </main>
      </div>
    </div>
    </RealtimeProvider>
  );
}
