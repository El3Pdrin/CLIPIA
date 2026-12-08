import Link from "next/link";
import { Logo } from "@/components/logo";
import { BRAND } from "@/lib/config";

export function PublicFooter() {
  return (
    <footer className="border-t border-line bg-bg2/60">
      <div className="mx-auto grid max-w-7xl gap-8 px-4 py-12 md:grid-cols-4 lg:px-8">
        <div className="md:col-span-2">
          <Logo />
          <p className="mt-3 max-w-sm text-sm text-fg-muted">Clips virais e histórias animadas com inteligência artificial, em minutos.</p>
        </div>
        <div className="flex flex-col gap-2 text-sm">
          <span className="font-medium">Produto</span>
          <Link href="/#clips" className="text-fg-muted hover:text-fg">Criar Clipes</Link>
          <Link href="/#stories" className="text-fg-muted hover:text-fg">Vídeo 3D</Link>
          <Link href="/#pacotes" className="text-fg-muted hover:text-fg">Pacotes</Link>
        </div>
        <div className="flex flex-col gap-2 text-sm">
          <span className="font-medium">Legal</span>
          <Link href="/termos" className="text-fg-muted hover:text-fg">Termos de uso</Link>
          <Link href="/privacidade" className="text-fg-muted hover:text-fg">Privacidade</Link>
          <Link href="/#faq" className="text-fg-muted hover:text-fg">Política de reembolso</Link>
        </div>
      </div>
      <div className="border-t border-line py-6 text-center text-xs text-fg-muted">
        © {new Date().getFullYear()} {BRAND}. Todos os direitos reservados.
      </div>
    </footer>
  );
}
