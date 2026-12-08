"use client";
import { Loader2, CheckCircle2, XCircle } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { JobStatusBadge, RefundBadge } from "@/components/status-badge";
import { useJob } from "@/hooks/use-projects";
import { JOB_TYPE_LABEL } from "@/lib/constants";
import type { Job } from "@/lib/types";
import { cn } from "@/lib/utils";

const STAGE_LABEL: Record<string, string> = {
  queued: "Aguardando na fila",
  uploading: "Enviando",
  transcribing: "Transcrevendo áudio",
  analyzing: "Analisando momentos",
  selecting: "Selecionando melhores trechos",
  scripting: "Escrevendo roteiro",
  images: "Gerando imagens",
  animating: "Animando cenas",
  tts: "Gerando narração",
  narration: "Gerando narração",
  rendering: "Renderizando vídeo",
  finalizing: "Finalizando",
  done: "Concluído",
};

const PHASES = ["Aguardando", "Processando", "Finalizando", "Concluído"];

/** Fase derivada do status/etapa reais do job (sem estimativas). */
function phaseOf(job: Job) {
  if (job.status === "succeeded") return 3;
  if (job.status === "queued" || job.stage === "queued") return 0;
  if (job.stage === "finalizing" || job.stage === "done") return 2;
  return 1;
}

export function JobPhases({ job }: { job: Job }) {
  const current = phaseOf(job);
  const failed = job.status === "failed" || job.status === "canceled" || job.status === "cancelled";
  return (
    <ol className="mt-4 grid grid-cols-4 gap-1.5" aria-label="Etapas do processamento">
      {PHASES.map((label, i) => {
        const done = !failed && (i < current || current === 3);
        const active = !failed && i === current && current !== 3;
        return (
          <li key={label} aria-current={active ? "step" : undefined} className="min-w-0">
            <span className={cn("block h-1 rounded-full transition-colors duration-500",
              done ? "bg-brand-light" : active ? "overflow-hidden bg-brand/30" : failed && i === current ? "bg-red-500/60" : "bg-line")}>
              {active && <span className="progress-indeterminate block h-full w-1/3 rounded-full bg-brand-light" />}
            </span>
            <span className={cn("mt-1.5 block truncate text-[11px]", done || active ? "text-fg" : "text-fg-muted")}>{label}</span>
          </li>
        );
      })}
    </ol>
  );
}

export function JobProgressView({ job }: { job: Job }) {
  const running = job.status === "queued" || job.status === "running";
  return (
    <Card className="animate-fade-up p-5">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          {running ? (
            <Loader2 className="size-5 animate-spin text-brand-light" />
          ) : job.status === "succeeded" ? (
            <CheckCircle2 className="size-5 text-emerald-400" />
          ) : (
            <XCircle className="size-5 text-red-400" />
          )}
          <div>
            <p className="font-medium">{JOB_TYPE_LABEL[job.type] ?? job.type}</p>
            <p className="text-xs text-fg-muted">{STAGE_LABEL[job.stage] ?? job.stage}</p>
          </div>
        </div>
        <JobStatusBadge status={job.status} />
      </div>
      <JobPhases job={job} />
      <Progress value={job.status === "succeeded" ? 100 : job.progress} className="mt-4" />
      <div className="mt-2 flex items-center justify-between text-xs text-fg-muted">
        <span>{job.status === "succeeded" ? 100 : job.progress}%</span>
        {job.is_mock && <span>Modo demonstração</span>}
      </div>
      {job.status === "failed" && (
        <div className="mt-3 rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-200">
          <p>{job.error_message ?? "O processamento falhou."}</p>
          {job.failure_kind === "technical" && (
            <p className="mt-1 text-xs">Falha técnica: os créditos reservados são devolvidos automaticamente.</p>
          )}
          <div className="mt-2">
            <RefundBadge status={job.refund_status} />
          </div>
        </div>
      )}
    </Card>
  );
}

export function JobTracker({ jobId, onDone }: { jobId: string; onDone?: (job: Job) => void }) {
  const { data } = useJob(jobId, onDone);
  if (!data) return null;
  return <JobProgressView job={data} />;
}
