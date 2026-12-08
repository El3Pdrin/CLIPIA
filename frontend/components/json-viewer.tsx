export function JsonViewer({ data, className }: { data: unknown; className?: string }) {
  return (
    <pre className={`max-h-[480px] overflow-auto rounded-xl border border-line bg-bg p-4 text-xs leading-relaxed text-brand-light/90 ${className ?? ""}`}>
      {JSON.stringify(data, null, 2)}
    </pre>
  );
}
