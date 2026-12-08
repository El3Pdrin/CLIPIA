/** Transição suave entre páginas da área logada (o template remonta a cada navegação). */
export default function AppTemplate({ children }: { children: React.ReactNode }) {
  return <div className="animate-fade-up">{children}</div>;
}
