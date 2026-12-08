"use client";
import * as React from "react";
import { MonitorUp, PlaySquare, Tv } from "lucide-react";
import { Card } from "@/components/ui/card";
import { JobProgressView, JobTracker } from "@/components/job-progress";
import { UploadDropzone } from "./upload-dropzone";
import { LinkImport } from "./link-import";
import type { Job } from "@/lib/types";
import { cn } from "@/lib/utils";

type Source = "upload" | "youtube" | "twitch";

const OPTIONS: { id: Source; label: string; desc: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: "upload", label: "Upload do computador", desc: "MP4, MOV, WEBM ou MKV", icon: MonitorUp },
  { id: "youtube", label: "Importar do YouTube", desc: "Link de vídeo público", icon: PlaySquare },
  { id: "twitch", label: "Importar da Twitch", desc: "Link de clipe", icon: Tv },
];

/** Etapa 1 de Criar Clipes: escolha da origem do vídeo. Depois da importação o fluxo é o mesmo do upload. */
export function SourcePicker({ projectId, importJob }: { projectId: string; importJob?: Job }) {
  const [source, setSource] = React.useState<Source>("upload");
  const [tracking, setTracking] = React.useState<string | null>(null);
  const activeId = tracking ?? (importJob && (importJob.status === "queued" || importJob.status === "running") ? importJob.id : null);

  if (activeId) {
    return (
      <Card className="p-6">
        <h2 className="mb-4 text-lg font-semibold">1. Importando seu vídeo</h2>
        <JobTracker jobId={activeId} onDone={() => setTracking(null)} />
      </Card>
    );
  }

  return (
    <Card className="p-6">
      <h2 className="text-lg font-semibold">1. Adicione seu vídeo</h2>
      <p className="mt-1 text-sm text-fg-muted">Escolha de onde vem o vídeo longo que será transformado em cortes.</p>
      {importJob?.status === "failed" && (
        <div className="mt-4">
          <JobProgressView job={importJob} />
        </div>
      )}
      <div className="mt-4 grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="Origem do vídeo">
        {OPTIONS.map((o) => (
          <button
            key={o.id}
            type="button"
            role="radio"
            aria-checked={source === o.id}
            onClick={() => setSource(o.id)}
            className={cn(
              "flex items-center gap-3 rounded-xl border p-3 text-left transition-colors",
              source === o.id ? "border-brand bg-brand/15" : "border-line bg-bg2 hover:border-brand/50",
            )}
          >
            <span className={cn("flex size-9 shrink-0 items-center justify-center rounded-lg", source === o.id ? "bg-brand text-white" : "bg-card-2 text-brand-light")}>
              <o.icon className="size-4" />
            </span>
            <span className="min-w-0">
              <span className="block text-sm font-medium">{o.label}</span>
              <span className="block text-xs text-fg-muted">{o.desc}</span>
            </span>
          </button>
        ))}
      </div>
      <div className="mt-5">
        {source === "upload" ? (
          <UploadDropzone projectId={projectId} bare />
        ) : (
          <LinkImport key={source} projectId={projectId} platform={source} onStarted={(j) => setTracking(j.id)} />
        )}
      </div>
    </Card>
  );
}
