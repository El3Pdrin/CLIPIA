"use client";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { AdminQueryState } from "@/components/admin/admin-ui";
import { useAdminObject } from "@/hooks/use-admin";
import { formatDateTime, formatNumber } from "@/lib/format";

interface Run {
  id: string;
  status: "running" | "success" | "partial" | "failed" | "interrupted";
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  processed: number;
  errors: number;
  reason: string | null;
  worker: string | null;
}

interface BillingMonitor {
  status: "ok" | "degraded";
  required: boolean;
  problems: string[];
  redis: "ok" | "error" | "unknown";
  queue: { name: string; status: string; backlog: number | null };
  worker: { status: string; hosts: string[] };
  beat: { status: string; seconds_since_heartbeat: number | null };
  last_run: Run | null;
  last_success: Run | null;
  seconds_since_success: number | null;
  stale_after_seconds: number;
  runs?: Run[];
}

const PROBLEMS: Record<string, string> = {
  redis_unavailable: "Redis inacessível",
  worker_down: "Worker billing parado",
  beat_down: "Celery Beat parado",
  queue_stalled: "Fila billing sem processar o agendamento",
  queue_backlog: "Fila billing acumulando tarefas",
  reconcile_stale: "Sem reconciliação bem-sucedida há mais de 2 horas",
  run_stuck: "Execução travada",
  last_run_failed: "Última execução falhou ou foi interrompida",
  last_run_partial: "Última execução com erro parcial",
  monitor_error: "Falha ao consultar o monitoramento",
};

const RUN_LABEL: Record<Run["status"], [string, "success" | "warning" | "destructive" | "info"]> = {
  success: ["sucesso", "success"],
  partial: ["parcial", "warning"],
  failed: ["falhou", "destructive"],
  interrupted: ["interrompida", "destructive"],
  running: ["em andamento", "info"],
};

function ago(s: number | null): string {
  if (s == null) return "nunca";
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  const h = Math.floor(s / 3600);
  return h < 48 ? `${h} h ${Math.floor((s % 3600) / 60)} min` : `${Math.floor(h / 24)} dias`;
}

function duration(ms: number | null): string {
  if (ms == null) return "—";
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1).replace(".", ",")} s`;
}

function State({ label, ok, text }: { label: string; ok: boolean; text: string }) {
  return (
    <div className="flex items-center justify-between border-b border-line/50 py-1 text-sm last:border-0">
      <span className="text-fg-muted">{label}</span>
      <Badge variant={ok ? "success" : "destructive"}>{text}</Badge>
    </div>
  );
}

export function BillingMonitorSection() {
  const q = useAdminObject("/admin/monitoring/billing");
  const m = q.data as unknown as BillingMonitor | undefined;
  const late = m ? m.seconds_since_success == null || m.seconds_since_success > m.stale_after_seconds : false;
  const last = m?.last_run;
  return (
    <section className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-[19px] font-semibold tracking-tight">Monitoramento financeiro</h2>
        <button type="button" onClick={() => q.refetch()} className="text-sm text-fg-muted hover:text-fg">
          {q.isFetching ? "Atualizando…" : "Atualizar"}
        </button>
      </div>
      <AdminQueryState isLoading={q.isLoading} error={q.error} />
      {m && (
        <>
          {late && (
            <div role="alert" className="rounded-lg border border-red-500/40 bg-red-500/10 p-4 text-sm text-red-200">
              <p className="font-semibold">Reconciliação atrasada</p>
              <p>
                Nenhuma execução bem-sucedida há {ago(m.seconds_since_success)} (limite: 2 horas). Pagamentos cujo webhook se perdeu
                não estão sendo recuperados.
              </p>
            </div>
          )}
          {m.problems.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {m.problems.map((p) => (
                <Badge key={p} variant="destructive">
                  {PROBLEMS[p] ?? p}
                </Badge>
              ))}
            </div>
          )}
          {!m.required && (
            <p className="text-sm text-fg-muted">Provedor de pagamento simulado: a reconciliação não é exigida neste ambiente.</p>
          )}
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="p-5">
              <p className="text-sm text-fg-muted">Status atual</p>
              <p className="mt-1">
                <Badge variant={m.status === "ok" ? "success" : "destructive"}>{m.status === "ok" ? "Saudável" : "Degradado"}</Badge>
              </p>
              <p className="mt-3 text-sm text-fg-muted">Desde a última execução bem-sucedida</p>
              <p className={`text-2xl font-bold ${late ? "text-red-300" : ""}`}>{ago(m.seconds_since_success)}</p>
            </Card>
            <Card className="p-5">
              <p className="mb-2 text-sm text-fg-muted">Última execução</p>
              {last ? (
                <ul className="space-y-1 text-sm">
                  <li className="flex justify-between">
                    <span className="text-fg-muted">Início</span>
                    <span>{formatDateTime(last.started_at)}</span>
                  </li>
                  <li className="flex justify-between">
                    <span className="text-fg-muted">Estado</span>
                    <Badge variant={RUN_LABEL[last.status][1]}>{RUN_LABEL[last.status][0]}</Badge>
                  </li>
                  <li className="flex justify-between">
                    <span className="text-fg-muted">Duração</span>
                    <span>{duration(last.duration_ms)}</span>
                  </li>
                  <li className="flex justify-between">
                    <span className="text-fg-muted">Registros processados</span>
                    <span>{formatNumber(last.processed)}</span>
                  </li>
                  <li className="flex justify-between">
                    <span className="text-fg-muted">Falhas</span>
                    <span>{formatNumber(last.errors)}</span>
                  </li>
                  {last.reason && <li className="pt-1 text-xs text-fg-muted">{last.reason}</li>}
                </ul>
              ) : (
                <p className="text-sm text-fg-muted">Nenhuma execução registrada.</p>
              )}
            </Card>
            <Card className="p-5">
              <p className="mb-2 text-sm text-fg-muted">Infraestrutura</p>
              <State label="Redis" ok={m.redis === "ok"} text={m.redis === "ok" ? "acessível" : "indisponível"} />
              <State
                label="Worker billing"
                ok={m.worker.status === "ok"}
                text={m.worker.status === "ok" ? `ativo (${m.worker.hosts.length})` : m.worker.status === "down" ? "parado" : "desconhecido"}
              />
              <State label="Celery Beat" ok={m.beat.status === "ok"} text={m.beat.status === "ok" ? "ativo" : m.beat.status === "down" ? "parado" : "desconhecido"} />
              <State
                label={`Fila ${m.queue.name}`}
                ok={m.queue.status === "ok"}
                text={`${m.queue.status === "ok" ? "ok" : m.queue.status === "backlog" ? "acumulando" : m.queue.status === "stalled" ? "parada" : "desconhecida"}${m.queue.backlog != null ? ` · ${m.queue.backlog}` : ""}`}
              />
            </Card>
          </div>
          {!!m.runs?.length && (
            <Card className="overflow-x-auto">
              <p className="p-5 pb-0 text-sm font-medium">Execuções recentes</p>
              <table className="mt-3 w-full text-sm">
                <thead className="text-left text-xs text-fg-muted">
                  <tr className="border-b border-line">
                    <th className="p-3 font-medium">Início</th>
                    <th className="p-3 font-medium">Estado</th>
                    <th className="p-3 text-right font-medium">Duração</th>
                    <th className="p-3 text-right font-medium">Registros</th>
                    <th className="p-3 text-right font-medium">Falhas</th>
                    <th className="p-3 font-medium">Motivo</th>
                  </tr>
                </thead>
                <tbody>
                  {m.runs.map((r) => (
                    <tr key={r.id} className="border-b border-line/60 last:border-0">
                      <td className="p-3">{formatDateTime(r.started_at)}</td>
                      <td className="p-3">
                        <Badge variant={RUN_LABEL[r.status][1]}>{RUN_LABEL[r.status][0]}</Badge>
                      </td>
                      <td className="p-3 text-right">{duration(r.duration_ms)}</td>
                      <td className="p-3 text-right">{formatNumber(r.processed)}</td>
                      <td className="p-3 text-right">{formatNumber(r.errors)}</td>
                      <td className="p-3 text-xs text-fg-muted">{r.reason ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
        </>
      )}
    </section>
  );
}
