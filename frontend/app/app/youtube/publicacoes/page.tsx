"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertTriangle, CalendarClock, CheckCircle2, ExternalLink, History, KeyRound, Pencil, RefreshCw, Send, Trash2, XCircle,
} from "lucide-react";
import { ErrorAlert, errorMessage } from "@/components/api-error";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { SwitchField } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import {
  useAuthorizeUpload, usePublicationAction, usePublicationHistory, usePublications, useYoutubeChannels,
} from "@/hooks/use-youtube";
import { formatDateTime } from "@/lib/format";
import type { Publication, PublicationList, PublicationStatus } from "@/lib/types";

type V = "success" | "warning" | "destructive" | "secondary" | "default" | "info";
const STATUS: Record<PublicationStatus, [string, V]> = {
  draft: ["Rascunho", "secondary"], in_review: ["Em revisão", "warning"], awaiting_approval: ["Aguardando aprovação", "info"],
  approved: ["Aprovado", "default"], scheduled: ["Agendado", "default"], preparing: ["Preparando upload", "info"],
  uploading: ["Enviando", "info"], published: ["Publicado", "success"], failed: ["Falha", "destructive"], cancelled: ["Cancelado", "secondary"],
};
const VIS: Record<string, string> = { private: "Privado", unlisted: "Não listado", public: "Público" };
const ACTION: Record<string, string> = {
  created: "Adicionado à fila", edited: "Dados alterados", confirmed: "Confirmado pelo usuário", upload_started: "Envio iniciado",
  resumed: "Envio retomado", uploaded: "Vídeo enviado", thumbnail: "Thumbnail", failed: "Falha", cancelled: "Cancelado", retry: "Reprocessamento",
};
const OAUTH_ERRORS: Record<string, string> = {
  negado: "A autorização foi cancelada ou recusada no Google.", escopo: "É preciso permitir o acesso aos dados do canal.",
  sem_canal: "A conta Google escolhida não possui um canal no YouTube.", limite: "Você atingiu o limite de canais conectados.",
  estado: "A autorização expirou. Tente novamente.", sessao: "Sua sessão expirou. Entre novamente e tente de novo.",
  google: "O Google não respondeu como esperado. Tente novamente em instantes.",
};
const EDITABLE: PublicationStatus[] = ["draft", "in_review", "awaiting_approval", "scheduled", "failed", "cancelled"];
const CANCELLABLE: PublicationStatus[] = ["draft", "in_review", "awaiting_approval", "approved", "scheduled", "preparing", "uploading", "failed"];
const DELETABLE: PublicationStatus[] = ["draft", "in_review", "awaiting_approval", "failed", "cancelled"];

function toLocalInput(iso: string | null) {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// ---------- editor ----------
function EditDialog({ pub, categories, open, onOpenChange }: { pub: Publication; categories: Record<string, string>; open: boolean; onOpenChange: (v: boolean) => void }) {
  const act = usePublicationAction();
  const channels = useYoutubeChannels();
  const [f, setF] = React.useState(() => ({
    title: pub.title, description: pub.description, tags: pub.tags.join(", "), channel_id: pub.channel?.id ?? "", visibility: pub.visibility,
    scheduled: toLocalInput(pub.scheduled_at), thumbnail_asset_id: pub.thumbnail_asset_id ?? "", ...pub.options,
  }));
  const active = (channels.data?.items ?? []).filter((c) => c.status !== "disconnected");
  const save = () => {
    const body: Record<string, unknown> = {
      title: f.title, description: f.description, tags: f.tags.split(",").map((t) => t.trim()).filter(Boolean), visibility: f.visibility,
      thumbnail_asset_id: f.thumbnail_asset_id || null,
      options: { category_id: f.category_id, default_language: f.default_language || null, made_for_kids: f.made_for_kids,
        contains_synthetic_media: f.contains_synthetic_media, notify_subscribers: f.notify_subscribers },
    };
    if (f.channel_id) body.channel_id = f.channel_id;
    if (f.scheduled) body.scheduled_at = new Date(f.scheduled).toISOString(); else body.clear_schedule = true;
    act.mutate({ id: pub.id, method: "PATCH", body }, {
      onSuccess: () => { toast.success("Rascunho salvo."); onOpenChange(false); },
      onError: (e) => toast.error("Não foi possível salvar", errorMessage(e)),
    });
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Editar publicação</DialogTitle>
          <DialogDescription>Salvar mantém como rascunho. Alterações depois da confirmação exigem nova revisão e confirmação.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5 sm:col-span-2"><Label>Título</Label><Input value={f.title} maxLength={100} onChange={(e) => setF({ ...f, title: e.target.value })} />
            <p className="text-right text-xs text-fg-muted">{f.title.length}/100</p></div>
          <div className="space-y-1.5 sm:col-span-2"><Label>Descrição</Label><Textarea rows={7} maxLength={5000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></div>
          <div className="space-y-1.5 sm:col-span-2"><Label>Tags (separadas por vírgula)</Label><Textarea rows={2} value={f.tags} onChange={(e) => setF({ ...f, tags: e.target.value })} /></div>
          <div className="space-y-1.5"><Label>Canal</Label>
            <NativeSelect value={f.channel_id} onChange={(e) => setF({ ...f, channel_id: e.target.value })}>
              <option value="" disabled>Selecione</option>
              {active.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
            </NativeSelect>
            {!active.length && <p className="text-xs text-fg-muted">Conecte um canal em <Link href="/app/youtube/canais" className="underline">Meus Canais</Link>.</p>}
          </div>
          <div className="space-y-1.5"><Label>Visibilidade</Label>
            <NativeSelect value={f.visibility} onChange={(e) => setF({ ...f, visibility: e.target.value as Publication["visibility"] })}>
              <option value="private">Privado</option><option value="unlisted">Não listado</option><option value="public">Público</option>
            </NativeSelect></div>
          <div className="space-y-1.5"><Label>Agendar para (opcional)</Label>
            <Input type="datetime-local" value={f.scheduled} onChange={(e) => setF({ ...f, scheduled: e.target.value })} />
            {f.scheduled && <button type="button" className="text-xs text-fg-muted underline" onClick={() => setF({ ...f, scheduled: "" })}>Remover agendamento</button>}
          </div>
          <div className="space-y-1.5"><Label>Categoria</Label>
            <NativeSelect value={f.category_id} onChange={(e) => setF({ ...f, category_id: e.target.value })}>
              {Object.entries(categories).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </NativeSelect></div>
          <div className="space-y-1.5"><Label>Idioma do vídeo</Label>
            <NativeSelect value={f.default_language ?? ""} onChange={(e) => setF({ ...f, default_language: e.target.value })}>
              <option value="pt-BR">Português (Brasil)</option><option value="pt-PT">Português (Portugal)</option><option value="en">Inglês</option><option value="es">Espanhol</option>
            </NativeSelect></div>
          <fieldset className="space-y-1.5">
            <legend className="mb-1.5 text-sm font-medium">É conteúdo feito para crianças?</legend>
            <label className="mr-4 inline-flex items-center gap-2 text-sm"><input type="radio" checked={f.made_for_kids === true} onChange={() => setF({ ...f, made_for_kids: true })} className="accent-[var(--color-brand)]" />Sim</label>
            <label className="inline-flex items-center gap-2 text-sm"><input type="radio" checked={f.made_for_kids === false} onChange={() => setF({ ...f, made_for_kids: false })} className="accent-[var(--color-brand)]" />Não</label>
            <p className="text-xs text-fg-muted">Declaração obrigatória do YouTube.</p>
          </fieldset>
          <div className="space-y-3 sm:col-span-2">
            <SwitchField checked={f.contains_synthetic_media} onCheckedChange={(v) => setF({ ...f, contains_synthetic_media: v })}
              label="Informar ao YouTube que o vídeo contém conteúdo alterado ou sintético (gerado por IA)" />
            <SwitchField checked={f.notify_subscribers} onCheckedChange={(v) => setF({ ...f, notify_subscribers: v })} label="Notificar inscritos" />
          </div>
          <div className="space-y-2 sm:col-span-2">
            <Label>Thumbnail</Label>
            {pub.thumbnails.length ? (
              <div className="flex flex-wrap gap-2">
                {pub.thumbnails.map((t) => (
                  <button key={t.id} type="button" onClick={() => setF({ ...f, thumbnail_asset_id: t.id })}
                    className={`h-16 w-28 overflow-hidden rounded border-2 ${f.thumbnail_asset_id === t.id ? "border-brand" : "border-line"}`}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    {t.url && <img src={t.url} alt="Thumbnail" className="h-full w-full object-cover" />}
                  </button>
                ))}
              </div>
            ) : <p className="text-xs text-fg-muted">Nenhuma thumbnail nesta produção.</p>}
            {pub.project && <Link href={`/app/youtube/produzir/${pub.project.id}`} className="text-xs text-brand-light underline">Criar ou editar thumbnails na produção</Link>}
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Fechar</Button>
          <Button onClick={save} loading={act.isPending}>Salvar rascunho</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ---------- confirmação explícita ----------
function ConfirmPublish({ pub, open, onOpenChange }: { pub: Publication; open: boolean; onOpenChange: (v: boolean) => void }) {
  const act = usePublicationAction();
  const [agree, setAgree] = React.useState(false);
  const when = pub.scheduled_at ? "schedule" : "now";
  const go = () => act.mutate({ id: pub.id, path: "/confirm", body: { fingerprint: pub.fingerprint, when } }, {
    onSuccess: (p) => { toast.success(p.status === "scheduled" ? "Agendamento confirmado." : "Envio iniciado."); onOpenChange(false); },
    onError: (e) => toast.error("Não foi possível confirmar", errorMessage(e)),
  });
  return (
    <Dialog open={open} onOpenChange={(v) => { onOpenChange(v); if (!v) setAgree(false); }}>
      <DialogContent className="max-h-[90vh] max-w-xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{when === "schedule" ? "Confirmar agendamento no YouTube" : "Confirmar publicação no YouTube"}</DialogTitle>
          <DialogDescription>Confira exatamente o que será enviado. Nada é publicado sem esta confirmação.</DialogDescription>
        </DialogHeader>
        <dl className="space-y-3 text-sm">
          <div><dt className="text-xs text-fg-muted">Canal de destino</dt><dd className="font-medium">{pub.channel?.title ?? "—"}</dd></div>
          <div><dt className="text-xs text-fg-muted">Título</dt><dd className="font-medium">{pub.title}</dd></div>
          <div><dt className="text-xs text-fg-muted">Descrição</dt>
            <dd className="max-h-40 overflow-y-auto whitespace-pre-wrap rounded-lg border border-line bg-bg p-2 text-xs">{pub.description || "(sem descrição)"}</dd></div>
          <div><dt className="text-xs text-fg-muted">Thumbnail</dt>
            <dd>{pub.thumbnail_url
              // eslint-disable-next-line @next/next/no-img-element
              ? <img src={pub.thumbnail_url} alt="Thumbnail" className="mt-1 w-48 rounded border border-line" />
              : "Gerada automaticamente pelo YouTube"}</dd></div>
          <div className="flex gap-8">
            <div><dt className="text-xs text-fg-muted">Visibilidade</dt><dd className="font-medium">{VIS[pub.visibility]}</dd></div>
            <div><dt className="text-xs text-fg-muted">Data e horário</dt><dd className="font-medium">{pub.scheduled_at ? formatDateTime(pub.scheduled_at) : "Agora, ao confirmar"}</dd></div>
          </div>
          <div className="text-xs text-fg-muted">Feito para crianças: {pub.options.made_for_kids ? "sim" : "não"} · Conteúdo sintético declarado: {pub.options.contains_synthetic_media ? "sim" : "não"}</div>
        </dl>
        <label className="mt-2 flex items-start gap-2 rounded-lg border border-line p-3 text-sm">
          <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} className="mt-0.5 accent-[var(--color-brand)]" />
          Revisei os dados acima e autorizo a CLIPIA a enviar este vídeo para o canal indicado.
        </label>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Voltar</Button>
          <Button disabled={!agree || !pub.fingerprint} loading={act.isPending} onClick={go}>
            {when === "schedule" ? <><CalendarClock className="size-4" />Confirmar agendamento</> : <><Send className="size-4" />Publicar agora</>}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function HistoryDialog({ id, onClose }: { id: string | null; onClose: () => void }) {
  const q = usePublicationHistory(id);
  return (
    <Dialog open={!!id} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-h-[85vh] max-w-lg overflow-y-auto">
        <DialogHeader><DialogTitle>Histórico da publicação</DialogTitle></DialogHeader>
        {q.isLoading ? <Skeleton className="h-32" /> : q.error ? <ErrorAlert error={q.error} /> : (
          <ol className="space-y-2 text-sm">
            {(q.data?.items ?? []).map((a) => (
              <li key={a.id} className="flex gap-2">
                {a.outcome === "ok" ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-400" /> : <XCircle className="mt-0.5 size-4 shrink-0 text-red-400" />}
                <div><p className="font-medium">{ACTION[a.action] ?? a.action} <span className="text-xs font-normal text-fg-muted">· {formatDateTime(a.created_at)}</span></p>
                  {a.message && <p className="text-xs text-fg-muted">{a.message}</p>}</div>
              </li>
            ))}
          </ol>
        )}
      </DialogContent>
    </Dialog>
  );
}

// ---------- cartão ----------
function PubCard({ pub, data, onHistory }: { pub: Publication; data: PublicationList; onHistory: (id: string) => void }) {
  const act = usePublicationAction();
  const authorize = useAuthorizeUpload();
  const [edit, setEdit] = React.useState(false);
  const [confirm, setConfirm] = React.useState(false);
  const [cancel, setCancel] = React.useState(false);
  const [del, setDel] = React.useState(false);
  const [label, variant] = STATUS[pub.status];
  const issues = pub.status === "in_review" ? pub.review.issues ?? [] : [];
  const busy = act.isPending;
  const run = (path: string, ok: string, after?: (p: Publication) => void) =>
    act.mutate({ id: pub.id, path }, { onSuccess: (p) => { toast.success(ok); after?.(p); }, onError: (e) => toast.error("Não foi possível concluir", errorMessage(e)) });
  return (
    <div className="rounded-2xl border border-line bg-card p-4">
      <div className="flex flex-col gap-4 sm:flex-row">
        <div className="aspect-video w-full shrink-0 overflow-hidden rounded-xl border border-line bg-bg sm:w-48">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {pub.thumbnail_url && <img src={pub.thumbnail_url} alt="" className="h-full w-full object-cover" />}
        </div>
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <h3 className="font-semibold leading-snug">{pub.title}</h3>
            <Badge variant={variant}>{label}</Badge>
          </div>
          <p className="text-xs text-fg-muted">
            {pub.channel?.title ?? "Sem canal"} · {VIS[pub.visibility]}
            {pub.scheduled_at && <> · <CalendarClock className="inline size-3" /> {formatDateTime(pub.scheduled_at)}</>}
            {pub.published_at && <> · enviado em {formatDateTime(pub.published_at)}</>}
          </p>
          {pub.tags.length > 0 && <p className="truncate text-xs text-fg-muted">{pub.tags.slice(0, 8).join(" · ")}</p>}
          {["preparing", "uploading"].includes(pub.status) && (
            <div><div className="h-1.5 rounded-full bg-bg"><div className="h-1.5 rounded-full bg-brand transition-all" style={{ width: `${pub.progress}%` }} /></div>
              <p className="mt-1 text-xs text-fg-muted">{pub.progress}%</p></div>
          )}
          {pub.error_message && <p className="flex gap-1.5 text-xs text-red-300"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" />{pub.error_message}</p>}
          {pub.status === "published" && pub.thumbnail_status === "failed" && (
            <p className="text-xs text-amber-300">O YouTube não aceitou a thumbnail personalizada (o canal pode precisar de verificação).</p>
          )}
          {issues.length > 0 && (
            <ul className="space-y-1 rounded-lg border border-amber-500/30 bg-amber-500/10 p-2 text-xs">
              {issues.map((i) => (
                <li key={i.code} className="flex flex-wrap items-center gap-2">
                  <AlertTriangle className="size-3.5 text-amber-300" />{i.message}
                  {i.code === "escopo_upload" && (
                    <Button size="sm" variant="outline" disabled={!data.google.available} loading={authorize.isPending}
                      onClick={() => authorize.mutate(pub.channel?.id, { onError: (e) => toast.error("Não foi possível iniciar a autorização", errorMessage(e)) })}>
                      <KeyRound className="size-3.5" />Autorizar no Google
                    </Button>
                  )}
                  {i.code === "canal_reconectar" && <Link href="/app/youtube/canais" className="underline">Reconectar</Link>}
                </li>
              ))}
            </ul>
          )}
          <div className="flex flex-wrap gap-1.5 pt-1">
            {EDITABLE.includes(pub.status) && <Button size="sm" variant="outline" disabled={busy} onClick={() => setEdit(true)}><Pencil className="size-3.5" />Editar</Button>}
            {["draft", "in_review", "cancelled", "failed"].includes(pub.status) && !pub.can_retry && (
              <Button size="sm" disabled={busy} onClick={() => run("/review", "Revisão concluída.", (p) => { if (p.status === "awaiting_approval") setConfirm(true); })}>
                <CheckCircle2 className="size-3.5" />Revisar e publicar</Button>
            )}
            {pub.status === "awaiting_approval" && <Button size="sm" disabled={busy} onClick={() => setConfirm(true)}><Send className="size-3.5" />{pub.scheduled_at ? "Confirmar agendamento" : "Confirmar publicação"}</Button>}
            {pub.can_retry && <Button size="sm" disabled={busy} onClick={() => run("/retry", pub.resumable ? "Retomando o envio." : "Reenvio iniciado.")}><RefreshCw className="size-3.5" />{pub.resumable ? "Retomar envio" : "Reprocessar"}</Button>}
            {pub.youtube_url && <a href={pub.youtube_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 rounded-md px-2 text-sm text-brand-light underline"><ExternalLink className="size-3.5" />Ver no YouTube</a>}
            {CANCELLABLE.includes(pub.status) && pub.status !== "draft" && pub.status !== "in_review" && pub.status !== "failed" && (
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => setCancel(true)}><XCircle className="size-3.5" />{pub.status === "scheduled" ? "Cancelar agendamento" : "Cancelar"}</Button>
            )}
            <Button size="sm" variant="ghost" onClick={() => onHistory(pub.id)}><History className="size-3.5" />Histórico</Button>
            {DELETABLE.includes(pub.status) && <Button size="sm" variant="ghost" aria-label="Remover da fila" disabled={busy} onClick={() => setDel(true)}><Trash2 className="size-3.5" /></Button>}
          </div>
        </div>
      </div>
      {edit && <EditDialog pub={pub} categories={data.categories} open={edit} onOpenChange={setEdit} />}
      <ConfirmPublish key={pub.fingerprint ?? "x"} pub={pub} open={confirm && pub.status === "awaiting_approval"} onOpenChange={setConfirm} />
      <ConfirmDialog open={cancel} onOpenChange={setCancel} title={pub.status === "scheduled" ? "Cancelar o agendamento?" : "Cancelar esta publicação?"}
        description={pub.status === "uploading" ? "O envio será interrompido. Para publicar depois, será preciso revisar e confirmar de novo." : "Para publicar depois, será preciso revisar e confirmar de novo."}
        confirmLabel="Cancelar publicação" destructive loading={busy}
        onConfirm={() => act.mutate({ id: pub.id, path: "/cancel" }, { onSuccess: () => { toast.success("Publicação cancelada."); setCancel(false); }, onError: (e) => toast.error("Não foi possível cancelar", errorMessage(e)) })} />
      <ConfirmDialog open={del} onOpenChange={setDel} title="Remover da fila?" confirmLabel="Remover" destructive loading={busy}
        onConfirm={() => act.mutate({ id: pub.id, method: "DELETE" }, { onSuccess: () => { toast.success("Removido da fila."); setDel(false); }, onError: (e) => toast.error("Não foi possível remover", errorMessage(e)) })} />
    </div>
  );
}

function QueueView({ view }: { view: "queue" | "history" }) {
  const q = usePublications(view);
  const channels = useYoutubeChannels();
  const [historyId, setHistoryId] = React.useState<string | null>(null);
  if (q.error) return <ErrorAlert error={q.error} />;
  if (q.isLoading || !q.data) return <Skeleton className="h-48 rounded-2xl" />;
  const d = q.data;
  return (
    <div className="space-y-3">
      {view === "queue" && !d.google.available && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 text-sm">{d.google.message} A fila pode ser preparada, mas o envio fica indisponível.</div>
      )}
      {view === "queue" && channels.data && channels.data.items.length === 0 && (
        <div className="flex flex-col gap-3 rounded-2xl border border-brand/40 bg-brand/10 p-4 text-sm sm:flex-row sm:items-center sm:justify-between">
          <p>Para publicar, conecte um canal do YouTube. A conexão é feita pelo Google, sem pedir sua senha, e nenhum vídeo é enviado sem a sua confirmação.</p>
          <Button asChild size="sm" className="shrink-0"><Link href="/app/youtube/canais">Conectar YouTube</Link></Button>
        </div>
      )}
      {view === "queue" && (
        <p className="text-xs text-fg-muted">Cota de envios da API do YouTube hoje: {d.quota.uploads_left} envio(s) disponível(is). Reinicia em {formatDateTime(d.quota.resets_at)}.</p>
      )}
      {d.items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-line p-10 text-center text-sm text-fg-muted">
          {view === "queue" ? <>Nenhum vídeo na fila. Finalize uma produção e use <b>Enviar para a fila</b> na aba Vídeo.</> : "Nenhuma publicação concluída ou cancelada ainda."}
        </div>
      ) : d.items.map((p) => <PubCard key={p.id} pub={p} data={d} onHistory={setHistoryId} />)}
      <HistoryDialog id={historyId} onClose={() => setHistoryId(null)} />
    </div>
  );
}

function Page() {
  const params = useSearchParams();
  const router = useRouter();
  const handled = React.useRef(false);
  React.useEffect(() => {
    if (handled.current) return;
    const ok = params.get("conectado");
    const err = params.get("erro");
    if (!ok && !err) return;
    handled.current = true;
    if (ok) toast.success("Envio de vídeos autorizado. Revise a publicação novamente.");
    else toast.error("Não foi possível autorizar", OAUTH_ERRORS[err ?? ""] ?? OAUTH_ERRORS.google);
    router.replace("/app/youtube/publicacoes");
  }, [params, router]);
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold">Fila de Publicação</h1>
        <p className="mt-1 text-sm text-fg-muted">Revise, agende e envie seus vídeos ao YouTube pela API oficial. Nada é publicado sem a sua confirmação.</p>
      </div>
      <Tabs defaultValue="queue">
        <TabsList><TabsTrigger value="queue">Fila</TabsTrigger><TabsTrigger value="history">Histórico</TabsTrigger></TabsList>
        <TabsContent value="queue" className="mt-5"><QueueView view="queue" /></TabsContent>
        <TabsContent value="history" className="mt-5"><QueueView view="history" /></TabsContent>
      </Tabs>
    </div>
  );
}

export default function PublicacoesPage() {
  return <React.Suspense fallback={<Skeleton className="h-64 rounded-2xl" />}><Page /></React.Suspense>;
}
