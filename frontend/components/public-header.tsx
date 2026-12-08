import Link from "next/link";
import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";

export function PublicHeader() {
  return (
    <header className="sticky top-0 z-40 border-b border-line/60 bg-bg/70 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-7xl items-center gap-6 px-4 lg:px-8">
        <Logo />
        <nav className="hidden items-center gap-6 text-sm text-fg-muted md:flex">
          <a href="#clips" className="hover:text-fg">Criar Clipes</a>
          <a href="#stories" className="hover:text-fg">Vídeo 3D</a>
          <a href="#como-funciona" className="hover:text-fg">Como funciona</a>
          <a href="#pacotes" className="hover:text-fg">Pacotes</a>
          <a href="#faq" className="hover:text-fg">FAQ</a>
        </nav>
        <div className="ml-auto flex items-center gap-2">
          <Button asChild variant="ghost" size="sm">
            <Link href="/login">Entrar</Link>
          </Button>
          <Button asChild size="sm">
            <Link href="/cadastro">Criar conta</Link>
          </Button>
        </div>
      </div>
    </header>
  );
}
