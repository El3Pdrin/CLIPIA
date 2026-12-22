"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertOctagon, ArrowLeft, BarChart3, Briefcase, CreditCard, DollarSign, Gauge, LineChart, Megaphone, Menu, Plug, Repeat, ShieldAlert, Tags, ScrollText, Users } from "lucide-react";
import { SidebarNav } from "@/components/app-shell";
import { AccessDenied } from "@/components/api-error";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { useMe } from "@/hooks/use-auth";
import { ApiError } from "@/lib/api";

const ADMIN_NAV = [
  { href: "/admin", label: "Dashboard", icon: Gauge },
  { href: "/admin/metricas", label: "Métricas", icon: LineChart },
  { href: "/admin/usuarios", label: "Usuários", icon: Users },
  { href: "/admin/moderacao", label: "Moderação", icon: ShieldAlert },
  { href: "/admin/jobs", label: "Jobs", icon: Briefcase },
  { href: "/admin/incidentes", label: "Incidentes", icon: AlertOctagon },
  { href: "/admin/pagamentos", label: "Pagamentos", icon: CreditCard },
  { href: "/admin/assinaturas", label: "Assinaturas", icon: Repeat },
  { href: "/admin/precos", label: "Preços e planos", icon: Tags },
  { href: "/admin/financeiro", label: "Financeiro", icon: DollarSign },
  { href: "/admin/custos", label: "Custos", icon: BarChart3 },
  { href: "/admin/provedores", label: "Provedores", icon: Plug },
  { href: "/admin/avisos", label: "Avisos", icon: Megaphone },
  { href: "/admin/auditoria", label: "Auditoria", icon: ScrollText },
];

export function AdminShell({ children }: { children: React.ReactNode }) {
  const { data: me, isLoading, error } = useMe();
  const router = useRouter();
  const [open, setOpen] = React.useState(false);

  React.useEffect(() => {
    if (error instanceof ApiError && error.status === 401) router.replace("/login?next=/admin");
  }, [error, router]);

  if (isLoading || (!me && !error)) {
    return (
      <div className="p-8">
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }
  if (!me || me.role !== "admin") return <AccessDenied />;

  const footer = (
    <Link href="/app" className="flex items-center gap-2 rounded-xl px-3 py-2 text-sm text-fg-muted hover:bg-card hover:text-fg">
      <ArrowLeft className="size-4" /> Voltar ao app
    </Link>
  );

  return (
    <div className="flex min-h-dvh">
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 border-r border-line-soft bg-bg-alt lg:block">
        <SidebarNav items={ADMIN_NAV} root="/admin" footer={footer} />
      </aside>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent side="left" className="lg:hidden">
          <DialogTitle className="sr-only">Menu admin</DialogTitle>
          <SidebarNav items={ADMIN_NAV} root="/admin" footer={footer} onNavigate={() => setOpen(false)} />
        </DialogContent>
      </Dialog>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line-soft bg-bg/85 px-4 backdrop-blur-xl lg:px-8">
          <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setOpen(true)} aria-label="Abrir menu">
            <Menu />
          </Button>
          <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-0.5 text-xs text-amber-300">Admin</span>
          <span className="ml-auto truncate text-sm text-fg-muted">{me.email}</span>
        </header>
        <main className="flex-1 px-4 py-6 lg:px-8 lg:py-8">
          <div className="mx-auto max-w-7xl">{children}</div>
        </main>
      </div>
    </div>
  );
}
