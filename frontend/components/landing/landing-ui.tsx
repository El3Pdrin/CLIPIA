"use client";
/** Componentes exclusivos da landing page (não usados nas páginas internas). */
import * as React from "react";
import Link from "next/link";
import { ArrowRight, ChevronLeft, ChevronRight, Menu, Sparkles, X } from "lucide-react";
import { Art, type ArtVariant } from "@/components/landing/art";
import { BRAND } from "@/lib/config";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/#inicio", label: "Início" },
  { href: "/#ferramentas", label: "Ferramentas" },
  { href: "/#sobre", label: "Sobre" },
  { href: "/precos", label: "Preços" },
  { href: "/app/comunidade", label: "Comunidade" },
];

export function LandingLogo() {
  return (
    <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight text-white">
      <span className="flex size-7 items-center justify-center rounded-lg bg-gradient-to-br from-[#7628D9] to-[#963FFF] shadow-[0_0_18px_-2px_#963FFF]">
        <Sparkles className="size-3.5 text-white" />
      </span>
      <span>{BRAND}</span>
    </Link>
  );
}

export function PrimaryLink({ href, children, className }: { href: string; children: React.ReactNode; className?: string }) {
  return (
    <Link
      href={href}
      className={cn(
        "inline-flex h-10 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7628D9] to-[#963FFF] px-5 text-sm font-semibold text-white shadow-[0_8px_30px_-8px_#963FFF] transition-[filter,transform] hover:brightness-110 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#B78AFF] focus-visible:ring-offset-2 focus-visible:ring-offset-[#080609] active:scale-[0.98]",
        className,
      )}
    >
      {children}
    </Link>
  );
}

export function LandingHeader() {
  const [open, setOpen] = React.useState(false);
  return (
    <header className="sticky top-0 z-50 border-b border-white/[0.06] bg-[#070609]/80 backdrop-blur-xl">
      <div className="relative mx-auto flex h-14 max-w-[1240px] items-center gap-8 px-4 lg:px-8">
        <LandingLogo />
        <nav className="absolute left-1/2 hidden -translate-x-1/2 items-center gap-1 text-[13px] lg:flex" aria-label="Navegação da página">
          {NAV.map((n) => (
            <Link key={n.href} href={n.href} className="rounded-lg px-3.5 py-1.5 text-[#A5A0AA] transition-colors hover:text-white">
              {n.label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <Link href="/login" className="hidden h-9 items-center rounded-xl px-3 text-sm font-medium text-white transition-colors hover:bg-[#190D29] sm:inline-flex">
            Entrar
          </Link>
          <PrimaryLink href="/cadastro" className="h-9 px-4">
            Começar agora
          </PrimaryLink>
          <button
            type="button"
            className="flex size-9 items-center justify-center rounded-xl text-white hover:bg-[#190D29] lg:hidden"
            aria-label={open ? "Fechar menu" : "Abrir menu"}
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
          >
            {open ? <X className="size-5" /> : <Menu className="size-5" />}
          </button>
        </div>
      </div>
      {open && (
        <nav className="border-t border-[#190D29] bg-[#080609] px-4 pb-4 pt-2 lg:hidden" aria-label="Navegação da página (celular)">
          {NAV.map((n) => (
            <Link key={n.href} href={n.href} onClick={() => setOpen(false)} className="block rounded-xl px-3 py-3 text-[15px] text-white hover:bg-[#190D29]">
              {n.label}
            </Link>
          ))}
          <Link href="/login" className="mt-1 block rounded-xl px-3 py-3 text-[15px] text-[#B78AFF] hover:bg-[#190D29] sm:hidden">
            Entrar
          </Link>
        </nav>
      )}
    </header>
  );
}

/** Card de vitrine: imagem ocupando o card, título curto abaixo. Clicável só quando há destino real. */
export function MediaCard({
  art,
  title,
  subtitle,
  href,
  aspect = "aspect-[16/10]",
  className,
  badge,
}: {
  art: ArtVariant;
  title: string;
  subtitle?: string;
  href?: string;
  aspect?: string;
  className?: string;
  badge?: string;
}) {
  const body = (
    <>
      <div className={cn("relative overflow-hidden rounded-2xl border border-[#190D29] bg-[#080609] transition-[border-color,box-shadow] duration-300 group-hover:border-[#7628D9]/70 group-hover:shadow-[0_0_40px_-12px_#963FFF]", aspect)}>
        <div className="absolute inset-0 transition-transform duration-700 ease-out group-hover:scale-[1.04]">
          <Art variant={art} label={title} />
        </div>
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#080609]/50 via-transparent to-transparent" />
        {badge && (
          <span className="absolute left-3 top-3 rounded-full border border-[#B78AFF]/30 bg-[#080609]/70 px-2.5 py-1 text-[11px] font-medium text-[#B78AFF] backdrop-blur">
            {badge}
          </span>
        )}
      </div>
      <div className="mt-2.5 px-0.5">
        <p className="truncate text-sm font-medium text-white">{title}</p>
        {subtitle && <p className="truncate text-xs text-[#A5A0AA]">{subtitle}</p>}
      </div>
    </>
  );
  const cls = cn("group block min-w-0 focus-visible:outline-none [&:focus-visible>div:first-child]:ring-2 [&:focus-visible>div:first-child]:ring-[#B78AFF]", className);
  return href ? (
    <Link href={href} className={cls}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  );
}

export function SectionTitle({ title, action, id }: { title: string; action?: React.ReactNode; id?: string }) {
  return (
    <div className="mb-5 flex items-end justify-between gap-4">
      <h2 id={id} className="text-lg font-bold uppercase tracking-[0.08em] text-white sm:text-xl">
        {title}
      </h2>
      {action}
    </div>
  );
}

export function SeeAll({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <Link href={href} className="inline-flex shrink-0 items-center gap-1 text-sm font-medium text-[#B78AFF] transition-colors hover:text-white">
      {children} <ArrowRight className="size-4" />
    </Link>
  );
}

/** Galeria horizontal: rolagem por toque no celular, setas laterais no desktop. */
export function Rail({ title, items, action, labelledBy }: {
  title: string;
  items: { art: ArtVariant; title: string; subtitle?: string; href?: string }[];
  action?: React.ReactNode;
  labelledBy: string;
}) {
  const ref = React.useRef<HTMLDivElement>(null);
  const [edges, setEdges] = React.useState({ start: true, end: false });
  const update = React.useCallback(() => {
    const el = ref.current;
    if (!el) return;
    setEdges({ start: el.scrollLeft < 8, end: el.scrollLeft + el.clientWidth >= el.scrollWidth - 8 });
  }, []);
  React.useEffect(() => {
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, [update]);
  const go = (dir: 1 | -1) => ref.current?.scrollBy({ left: dir * ref.current.clientWidth * 0.85, behavior: "smooth" });

  return (
    <div>
      <SectionTitle title={title} id={labelledBy} action={action} />
      <div className="group/rail relative">
        <div
          ref={ref}
          onScroll={update}
          role="list"
          aria-labelledby={labelledBy}
          className="-mx-4 flex snap-x snap-mandatory scroll-px-4 gap-3 overflow-x-auto scroll-smooth px-4 pb-2 lg:scroll-px-8 [scrollbar-width:none] sm:gap-4 lg:-mx-8 lg:px-8 [&::-webkit-scrollbar]:hidden"
        >
          {items.map((it) => (
            <div key={it.title} role="listitem" className="w-[46%] shrink-0 snap-start sm:w-[30%] md:w-[23%] lg:w-[18%] xl:w-[15.5%]">
              <MediaCard {...it} aspect="aspect-[9/16]" />
            </div>
          ))}
        </div>
        {[-1, 1].map((d) => {
          const hidden = d === -1 ? edges.start : edges.end;
          return (
            <button
              key={d}
              type="button"
              onClick={() => go(d as 1 | -1)}
              aria-label={d === -1 ? "Ver anteriores" : "Ver próximos"}
              tabIndex={hidden ? -1 : 0}
              className={cn(
                "absolute top-[calc(50%-1.25rem)] hidden size-11 -translate-y-1/2 items-center justify-center rounded-full border border-[#7628D9]/50 bg-[#080609]/85 text-white shadow-[0_0_24px_-6px_#963FFF] backdrop-blur transition-opacity hover:bg-[#190D29] md:flex",
                d === -1 ? "-left-2 lg:-left-4" : "-right-2 lg:-right-4",
                hidden ? "pointer-events-none opacity-0" : "opacity-100",
              )}
            >
              {d === -1 ? <ChevronLeft className="size-5" /> : <ChevronRight className="size-5" />}
            </button>
          );
        })}
      </div>
    </div>
  );
}
