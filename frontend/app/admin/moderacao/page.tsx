"use client";
import * as React from "react";
import Link from "next/link";
import { ExternalLink, FileVideo, MessageSquare, MessagesSquare, ShieldCheck, Trash2, Undo2 } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Skeleton } from "@/components/ui/skeleton";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { useModerationQueue, useResolveReport, useRestorePost, type ModerationItem } from "@/hooks/use-admin";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

const TYPE = {
  post: { label: "Publicação", icon: FileVideo },
  comment: { label: "Comentário", icon: MessageSquare },
  message: { label: "Mensagem", icon: MessagesSquare },
} as const;
const REASON: Record<string, string> = {
  spam: "Spam",
  ofensivo: "Ofensivo",
  violencia: "Violência",
  sexual: "Conteúdo sexual",
  direitos_autorais: "Direitos autorais",
  enganoso: "Enganoso",
  assedio: "Assédio",
  outro: "Outro",
};
const STATUSES = [
  { key: "open", label: "Abertas" },
  { key: "resolved", label: "Removidas" },
  { key: "dismissed", label: "Arquivadas" },
];
const PAGE = 20;

type Decision = { item: ModerationItem; action: "remove" | "dismiss" } | null;

export default function ModerationPage() {
  const [status, setStatus] = React.useState("open");
  const [type, setType] = React.useState<string>("");
  const [offset, setOffset] = React.useState(0);
  const q = useModerationQueue({ status, target_type: type || undefined, offset });
  const [decision, setDecision] = React.useState<Decision>(null);
  const s = q.data?.summary;

  return (
    <div>
      <PageHeader title="Moderação" description="Denúncias da comunidade e do bate-papo, agrupadas por conteúdo." />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {STATUSES.map((st) => (
          <Chip key={st.key} active={status === st.key} onClick={() => { setStatus(st.key); setOffset(0); }}>
            {st.label}
            {st.key === "open" && s ? ` (${s.total})` : ""}
          </Chip>
        ))}
        <span className="mx-1 h-5 w-px bg-line" />
        <Chip active={!type} onClick={() => { setType(""); setOffset(0); }}>Todos</Chip>
        {(Object.keys(TYPE) as (keyof typeof TYPE)[]).map((t) => (
          <Chip key={t} active={type === t} onClick={() => { setType(t); setOffset(0); }}>
            {TYPE[t].label}s{status === "open" && s ? ` (${s[t]})` : ""}
          </Chip>
        ))}
      </div>
      <ErrorAlert error={q.error} className="mb-4" />
      {q.isLoading && <Skeleton className="h-64" />}
      {q.data && !q.data.items.length && (
        <EmptyState
          icon={ShieldCheck}
          title={status === "open" ? "Nenhuma denúncia aberta" : "Nada por aqui"}
          description={status === "open" ? "A comunidade está tranquila." : "Nenhuma denúncia com esse filtro."}
        />
      )}
      <div className="space-y-4">
        {q.data?.items.map((item) => (
          <ReportCard key={`${item.target_type}:${item.target_id}`} item={item} open={status === "open"} onDecide={setDecision} />
        ))}
      </div>
      {q.data && q.data.total > PAGE && (
        <div className="mt-4 flex items-center justify-between text-sm text-fg-muted">
          <span>
            {offset + 1}–{Math.min(q.data.total, offset + PAGE)} de {q.data.total}
          </span>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Anterior</Button>
            <Button variant="outline" size="sm" disabled={offset + PAGE >= q.data.total} onClick={() => setOffset(offset + PAGE)}>
              Próxima
            </Button>
          </div>
        </div>
      )}
      {decision && <DecisionDialog key={`${decision.item.target_id}${decision.action}`} decision={decision} onClose={() => setDecision(null)} />}
    </div>
  );
}

function Chip({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "rounded-full border px-3 py-1 text-sm transition-colors",
        active ? "border-brand bg-brand/20 text-fg" : "border-line bg-card text-fg-muted hover:text-fg",
      )}
    >
      {children}
    </button>
  );
}

function ReportCard({ item, open, onDecide }: { item: ModerationItem; open: boolean; onDecide: (d: Decision) => void }) {
  const T = TYPE[item.target_type];
  const restore = useRestorePost();
  const c = item.content;
  const removed = c?.status === "removed";
  return (
    <Card className="p-5">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="flex items-center gap-1.5 font-medium">
              <T.icon className="size-4 text-brand-light" /> {c?.title ?? T.label}
            </span>
            <Badge variant={item.report_count >= 3 ? "destructive" : "warning"}>
              {item.report_count} {item.report_count === 1 ? "denúncia" : "denúncias"}
            </Badge>
            {Object.entries(item.reasons).map(([r, n]) => (
              <Badge key={r} variant="secondary">
                {REASON[r] ?? r}
                {n > 1 ? ` ×${n}` : ""}
              </Badge>
            ))}
            {removed && <Badge variant="destructive">removido</Badge>}
            {c?.status === "deleted" && <Badge variant="secondary">excluído pelo autor</Badge>}
          </div>
          {c ? (
            <p className="mt-3 whitespace-pre-wrap break-words rounded-xl border border-line bg-bg2 p-3 text-sm">
              {c.body || <span className="text-fg-muted">(sem texto)</span>}
            </p>
          ) : (
            <p className="mt-3 text-sm text-fg-muted">O conteúdo não existe mais.</p>
          )}
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-fg-muted">
            {item.author && (
              <Link href={`/admin/usuarios/${item.author.id}`} className="text-brand-light hover:underline">
                Autor: {item.author.name} {item.author.username && `(@${item.author.username})`}
              </Link>
            )}
            {item.author?.is_blocked && <Badge variant="destructive">autor bloqueado</Badge>}
            <span>Última denúncia: {formatDateTime(item.last_at)}</span>
            {c?.link && !removed && (
              <Link href={c.link} target="_blank" className="flex items-center gap-1 hover:text-fg">
                Abrir <ExternalLink className="size-3" />
              </Link>
            )}
          </div>
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer text-fg-muted hover:text-fg">Ver denúncias</summary>
            <ul className="mt-2 space-y-2">
              {item.reports.map((r, i) => (
                <li key={i} className="rounded-lg bg-bg2 px-3 py-2">
                  <span className="font-medium">{REASON[r.reason] ?? r.reason}</span>
                  <span className="text-fg-muted"> · {r.reporter ?? "Usuário"} · {formatDateTime(r.created_at)}</span>
                  {r.details && <p className="mt-1 text-fg-muted">{r.details}</p>}
                </li>
              ))}
            </ul>
          </details>
        </div>
        <div className="flex shrink-0 flex-row gap-2 lg:flex-col">
          {open && c && (
            <>
              <Button variant="destructive" size="sm" disabled={c.status !== "active"} onClick={() => onDecide({ item, action: "remove" })}>
                <Trash2 /> Remover
              </Button>
              <Button variant="outline" size="sm" onClick={() => onDecide({ item, action: "dismiss" })}>
                Arquivar
              </Button>
            </>
          )}
          {open && !c && (
            <Button variant="outline" size="sm" onClick={() => onDecide({ item, action: "dismiss" })}>
              Arquivar
            </Button>
          )}
          {item.target_type === "post" && removed && (
            <Button
              variant="secondary"
              size="sm"
              loading={restore.isPending}
              onClick={() =>
                restore.mutate(
                  { id: item.target_id, reason: "Restaurada após revisão da moderação" },
                  { onSuccess: () => toast.success("Publicação restaurada"), onError: (e) => toast.error("Falha ao restaurar", e.message) },
                )
              }
            >
              <Undo2 /> Restaurar
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}

function DecisionDialog({ decision, onClose }: { decision: NonNullable<Decision>; onClose: () => void }) {
  const resolve = useResolveReport();
  const { item, action } = decision;
  const [reason, setReason] = React.useState(action === "dismiss" ? "Sem violação das regras da comunidade" : "");
  const [block, setBlock] = React.useState(false);
  const valid = reason.trim().length >= 5;
  return (
    <ConfirmDialog
      open
      onOpenChange={(v) => !v && onClose()}
      title={action === "remove" ? `Remover ${TYPE[item.target_type].label.toLowerCase()}?` : "Arquivar denúncias?"}
      description={
        action === "remove"
          ? "O conteúdo deixa de ser exibido para todos e o autor é avisado com o motivo. Comentários e mensagens removidos não podem ser restaurados."
          : "As denúncias serão encerradas sem alterar o conteúdo."
      }
      confirmLabel={action === "remove" ? "Remover" : "Arquivar"}
      destructive={action === "remove"}
      loading={resolve.isPending}
      onConfirm={() => {
        if (!valid) return toast.error("Informe o motivo", "Mínimo de 5 caracteres.");
        resolve.mutate(
          { target_type: item.target_type, target_id: item.target_id, action, reason: reason.trim(), block_author: block },
          {
            onSuccess: (r) => {
              toast.success(
                action === "remove" ? "Conteúdo removido" : "Denúncias arquivadas",
                `${r.reports_closed} denúncia(s) encerrada(s)${r.author_blocked ? "; autor bloqueado" : ""}.`,
              );
              onClose();
            },
            onError: (e) => toast.error("Não foi possível concluir", e.message),
          },
        );
      }}
    >
      <div className="space-y-3">
        <div className="space-y-1.5">
          <Label htmlFor="mod-reason">Motivo {action === "remove" && "(enviado ao autor)"}</Label>
          <Textarea id="mod-reason" rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
        </div>
        {action === "remove" && item.author && !item.author.is_blocked && (
          <div className="flex items-center justify-between gap-3 rounded-xl border border-line p-3 text-sm">
            <span>Bloquear também a conta de {item.author.name}</span>
            <Switch checked={block} onCheckedChange={setBlock} label="Bloquear autor" />
          </div>
        )}
      </div>
    </ConfirmDialog>
  );
}
