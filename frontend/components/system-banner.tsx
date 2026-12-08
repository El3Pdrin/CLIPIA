"use client";
import { FlaskConical, Plug } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { useSystemConfig } from "@/hooks/use-auth";
import { PROVIDER_LABEL } from "@/lib/constants";

export function SystemBanner() {
  const { data } = useSystemConfig();
  if (!data) return null;
  const pending = Object.entries(data.providers ?? {}).filter(([, p]) => p && p.configured === false);
  const isMock = data.ai_provider_mode === "mock";
  if (!isMock && !pending.length) return null;
  return (
    <div className="mb-6 rounded-2xl border border-amber-500/30 bg-gradient-to-r from-amber-500/10 to-transparent p-4">
      {isMock && (
        <p className="flex items-center gap-2 text-sm font-medium text-amber-200">
          <FlaskConical className="size-4" /> Modo demonstração: provedores mock
        </p>
      )}
      {isMock && <p className="mt-1 text-xs text-fg-muted">Os vídeos gerados são simulações para teste do fluxo — nenhum provedor real de IA é chamado.</p>}
      {pending.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {pending.map(([kind, p]) => (
            <Badge key={kind} variant="warning">
              <Plug className="size-3" /> {PROVIDER_LABEL[kind] ?? p.label ?? kind}: aguardando configuração
            </Badge>
          ))}
        </div>
      )}
    </div>
  );
}
