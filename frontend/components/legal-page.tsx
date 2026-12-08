import { PublicHeader } from "@/components/public-header";
import { PublicFooter } from "@/components/public-footer";

export function LegalPage({ title, updated, children }: { title: string; updated: string; children: React.ReactNode }) {
  return (
    <>
      <PublicHeader />
      <main className="mx-auto max-w-3xl px-4 py-16 lg:px-8">
        <h1 className="text-3xl font-bold tracking-tight">{title}</h1>
        <p className="mt-2 text-sm text-fg-muted">Última atualização: {updated}</p>
        <div className="mt-10 space-y-8 text-sm leading-relaxed text-fg-muted [&_h2]:mb-3 [&_h2]:text-lg [&_h2]:font-semibold [&_h2]:text-fg [&_li]:ml-5 [&_li]:list-disc [&_ul]:space-y-1">
          {children}
        </div>
      </main>
      <PublicFooter />
    </>
  );
}
