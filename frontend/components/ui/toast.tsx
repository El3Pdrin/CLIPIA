"use client";
import * as React from "react";
import { CheckCircle2, Info, AlertTriangle, X, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";

type ToastKind = "success" | "error" | "info" | "warning";
interface ToastItem {
  id: number;
  kind: ToastKind;
  title: string;
  description?: string;
}

let counter = 0;
let items: ToastItem[] = [];
const listeners = new Set<(t: ToastItem[]) => void>();

function emit() {
  for (const l of listeners) l(items);
}

function push(kind: ToastKind, title: string, description?: string) {
  const id = ++counter;
  items = [...items, { id, kind, title, description }].slice(-5);
  emit();
  setTimeout(() => dismiss(id), 5000);
  return id;
}

export function dismiss(id: number) {
  items = items.filter((t) => t.id !== id);
  emit();
}

export const toast = Object.assign((title: string, description?: string) => push("info", title, description), {
  success: (title: string, description?: string) => push("success", title, description),
  error: (title: string, description?: string) => push("error", title, description),
  info: (title: string, description?: string) => push("info", title, description),
  warning: (title: string, description?: string) => push("warning", title, description),
});

const icons = { success: CheckCircle2, error: XCircle, info: Info, warning: AlertTriangle };
const colors = {
  success: "text-emerald-400",
  error: "text-red-400",
  info: "text-brand-light",
  warning: "text-amber-400",
};

export function Toaster() {
  const [list, setList] = React.useState<ToastItem[]>(items);
  React.useEffect(() => {
    listeners.add(setList);
    return () => {
      listeners.delete(setList);
    };
  }, []);
  return (
    <div aria-live="polite" className="pointer-events-none fixed bottom-4 right-4 z-[100] flex w-[calc(100%-2rem)] max-w-sm flex-col gap-2">
      {list.map((t) => {
        const Icon = icons[t.kind];
        return (
          <div
            key={t.id}
            role="status"
            className="animate-toast-in pointer-events-auto flex items-start gap-3 rounded-2xl border border-line bg-card-2/95 p-4 shadow-2xl shadow-black/50 backdrop-blur"
          >
            <Icon className={cn("mt-0.5 size-5 shrink-0", colors[t.kind])} />
            <div className="flex-1 text-sm">
              <p className="font-medium text-fg">{t.title}</p>
              {t.description && <p className="mt-0.5 text-fg-muted">{t.description}</p>}
            </div>
            <button onClick={() => dismiss(t.id)} className="text-fg-muted hover:text-fg" aria-label="Fechar notificação">
              <X className="size-4" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
