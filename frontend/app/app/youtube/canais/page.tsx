"use client";
import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle, ExternalLink, Lock, Plus, RefreshCw, ShieldCheck, Star, Tv, Unplug } from "lucide-react";
import { ErrorAlert, errorMessage } from "@/components/api-error";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toast";
import {
  useConnectYoutube,
  useDefaultChannel,
  useDisconnectChannel,
  useSyncChannel,
  useYoutubeChannels,
} from "@/hooks/use-youtube";
import { formatDateTime, formatNumber } from "@/lib/format";
import type { YoutubeChannel } from "@/lib/types";

const ERRORS: Record<string, string> = {
  negado: "A autorização foi cancelada ou recusada no Google.",
  escopo: "É preciso permitir o acesso aos dados do canal para conectar.",
  sem_canal: "A conta Google escolhida não possui um canal no YouTube.",
  limite: "Você atingiu o limite de canais conectados.",
  estado: "A autorização expirou ou é inválida. Tente conectar novamente.",
  sessao: "Sua sessão expirou durante a conexão. Entre novamente e tente de novo.",
  google: "O Google não respondeu como esperado. Tente novamente em instantes.",
};

const STATUS: Record<YoutubeChannel["status"], { label: string; variant: "success" | "warning" | "destructive" | "secondary" }> = {
  active: { label: "Conectado", variant: "success" },
  token_expired: { label: "Reconexão necessária", variant: "warning" },
  revoked: { label: "Acesso revogado", variant: "warning" },
  error: { label: "Erro de sincronização", variant: "destructive" },
  disconnected: { label: "Desconectado", variant: "secondary" },
};

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-[11px] text-fg-muted">{label}</p>
      <p className="text-base font-semibold tabular-nums">{value}</p>
    </div>
  );
}

function ChannelCard({ ch, onDisconnect, onReconnect, reconnecting }: {
  ch: YoutubeChannel;
  onDisconnect: () => void;
  onReconnect: () => void;
  reconnecting: boolean;
}) {
  const sync = useSyncChannel();
  const setDefault = useDefaultChannel();
  const st = STATUS[ch.status];
  const n = (v: number | null) => (v === null ? "—" : formatNumber(v));
  const channelUrl = `https://www.youtube.com/channel/${ch.youtube_channel_id}`;

  return (
    <div className="flex flex-col rounded-2xl border border-line bg-card p-5">
      <div className="flex items-start gap-4">
        {ch.thumbnail_url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={ch.thumbnail_url} alt="" className="size-14 shrink-0 rounded-full object-cover ring-1 ring-line" referrerPolicy="no-referrer" />
        ) : (
          <span className="flex size-14 shrink-0 items-center justify-center rounded-full bg-bg ring-1 ring-line">
            <Tv className="size-6 text-fg-muted" />
          </span>
        )}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="truncate font-semibold">{ch.title}</h3>
            {ch.is_default && (
              <Badge className="gap-1"><Star className="size-3" /> Padrão</Badge>
            )}
          </div>
          <a href={channelUrl} target="_blank" rel="noopener noreferrer" className="mt-0.5 inline-flex items-center gap-1 text-xs text-fg-muted hover:text-brand-light">
            {ch.custom_url ?? "Abrir no YouTube"} <ExternalLink className="size-3" />
          </a>
          <div className="mt-2"><Badge variant={st.variant}>{st.label}</Badge></div>
        </div>
      </div>

      <div className="mt-5 grid grid-cols-1 gap-3 min-[400px]:grid-cols-3 rounded-xl border border-line bg-bg/40 p-3">
        <Metric label="Inscritos" value={ch.hidden_subscriber_count ? "Ocultos" : n(ch.subscriber_count)} />
        <Metric label="Visualizações" value={n(ch.view_count)} />
        <Metric label="Vídeos" value={n(ch.video_count)} />
      </div>

      {ch.last_error && (
        <p className="mt-3 flex items-start gap-2 text-xs text-amber-300">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" /> {ch.last_error}
        </p>
      )}
      <p className="mt-3 text-[11px] text-fg-muted">
        Última sincronização: {ch.last_synced_at ? formatDateTime(ch.last_synced_at) : "nunca"}
      </p>

      <div className="mt-4 flex flex-wrap gap-2">
        {ch.status === "token_expired" || ch.status === "revoked" ? (
          <Button size="sm" onClick={onReconnect} loading={reconnecting}>
            <RefreshCw className="size-4" /> Reconectar
          </Button>
        ) : (
          <Button
            size="sm"
            variant="outline"
            loading={sync.isPending}
            onClick={() =>
              sync.mutate(ch.id, {
                onSuccess: (r) => (r.status === "active" ? toast.success("Canal sincronizado") : toast.warning("Sincronização incompleta", r.last_error ?? undefined)),
                onError: (e) => toast.error("Não foi possível sincronizar", errorMessage(e)),
              })
            }
          >
            <RefreshCw className="size-4" /> Sincronizar
          </Button>
        )}
        {!ch.is_default && ch.status === "active" && (
          <Button
            size="sm"
            variant="outline"
            loading={setDefault.isPending}
            onClick={() => setDefault.mutate(ch.id, { onError: (e) => toast.error("Não foi possível definir", errorMessage(e)) })}
          >
            <Star className="size-4" /> Definir como padrão
          </Button>
        )}
        <Button size="sm" variant="ghost" className="ml-auto text-red-300 hover:text-red-200" onClick={onDisconnect}>
          <Unplug className="size-4" /> Desconectar
        </Button>
      </div>
    </div>
  );
}

function ChannelsInner() {
  const q = useYoutubeChannels();
  const connect = useConnectYoutube();
  const disconnect = useDisconnectChannel();
  const [toRemove, setToRemove] = React.useState<YoutubeChannel | null>(null);
  const params = useSearchParams();
  const router = useRouter();
  const handled = React.useRef(false);

  React.useEffect(() => {
    if (handled.current) return;
    const ok = params.get("conectado");
    const err = params.get("erro");
    if (!ok && !err) return;
    handled.current = true;
    if (ok) toast.success(ok === "1" ? "Canal conectado com sucesso" : `${ok} canais conectados com sucesso`);
    else toast.error("Não foi possível conectar o canal", ERRORS[err ?? ""] ?? ERRORS.google);
    router.replace("/app/youtube/canais");
  }, [params, router]);

  const d = q.data;
  const full = d ? d.items.length >= d.max_channels : false;
  const doConnect = () => connect.mutate(undefined, { onError: (e) => toast.error("Não foi possível iniciar a conexão", errorMessage(e)) });

  return (
    <div>
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Meus Canais</h1>
          <p className="mt-1 max-w-2xl text-sm text-fg-muted">Conecte seus canais do YouTube para acompanhar os dados e, nas próximas etapas, publicar vídeos.</p>
        </div>
        {d?.available && (
          <Button onClick={doConnect} loading={connect.isPending} disabled={full} title={full ? "Limite de canais atingido" : undefined}>
            <Plus className="size-4" /> Conectar canal
          </Button>
        )}
      </div>

      {q.error && <ErrorAlert error={q.error} className="mt-6" />}

      {d && !d.available && (
        <div className="mt-6 flex items-start gap-3 rounded-2xl border border-line bg-card p-5">
          <AlertTriangle className="mt-0.5 size-5 shrink-0 text-amber-300" />
          <div>
            <p className="font-medium">Conexão com o YouTube indisponível</p>
            <p className="mt-1 text-sm text-fg-muted">{d.message}</p>
          </div>
        </div>
      )}

      <div className="mt-6 flex items-start gap-3 rounded-2xl border border-brand/25 bg-brand/5 p-4 text-sm">
        <ShieldCheck className="mt-0.5 size-5 shrink-0 text-brand-light" />
        <div className="space-y-1 text-fg-muted">
          <p><span className="font-medium text-fg">A CLIPIA nunca pede sua senha do Google.</span> Você autoriza na página oficial do Google e pode revogar o acesso a qualquer momento, aqui ou em myaccount.google.com/permissions.</p>
          <p className="flex items-center gap-1.5"><Lock className="size-3.5" /> Acesso solicitado agora: somente leitura dos dados do canal. Nenhum vídeo é publicado sem a sua confirmação.</p>
        </div>
      </div>

      <div className="mt-6">
        {q.isLoading ? (
          <div className="grid gap-4 md:grid-cols-2">
            <Skeleton className="h-64 rounded-2xl" />
            <Skeleton className="h-64 rounded-2xl" />
          </div>
        ) : d && d.items.length === 0 ? (
          <div className="flex flex-col items-center rounded-2xl border border-dashed border-line bg-card/50 px-6 py-14 text-center">
            <span className="flex size-14 items-center justify-center rounded-2xl bg-brand/15 ring-1 ring-brand/30">
              <Tv className="size-6 text-brand-light" />
            </span>
            <p className="mt-4 font-medium">Nenhum canal conectado</p>
            <p className="mt-1 max-w-sm text-sm text-fg-muted">
              {d.available ? "Conecte seu primeiro canal para ver inscritos, visualizações e vídeos no Estúdio." : "A conexão ficará disponível assim que o administrador configurar a integração com o Google."}
            </p>
            {d.available && (
              <Button className="mt-5" onClick={doConnect} loading={connect.isPending}>
                <Plus className="size-4" /> Conectar canal
              </Button>
            )}
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {d?.items.map((ch) => (
              <ChannelCard key={ch.id} ch={ch} onDisconnect={() => setToRemove(ch)} onReconnect={doConnect} reconnecting={connect.isPending} />
            ))}
          </div>
        )}
      </div>

      <ConfirmDialog
        open={toRemove !== null}
        onOpenChange={(v) => !v && setToRemove(null)}
        title={`Desconectar ${toRemove?.title ?? "canal"}?`}
        description="A CLIPIA apaga as credenciais deste canal e revoga o acesso no Google. Seus projetos não são afetados e você pode reconectar depois."
        confirmLabel="Desconectar"
        destructive
        loading={disconnect.isPending}
        onConfirm={() =>
          toRemove &&
          disconnect.mutate(toRemove.id, {
            onSuccess: () => {
              toast.success("Canal desconectado");
              setToRemove(null);
            },
            onError: (e) => toast.error("Não foi possível desconectar", errorMessage(e)),
          })
        }
      />
    </div>
  );
}

export default function YoutubeChannelsPage() {
  return (
    <React.Suspense fallback={<Skeleton className="h-64 rounded-2xl" />}>
      <ChannelsInner />
    </React.Suspense>
  );
}
