"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ArrowRight, Check, Clapperboard, Plus, Sparkles, Trash2, Wand2 } from "lucide-react";
import { ErrorAlert, errorMessage } from "@/components/api-error";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ProjectStatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { VoiceSelect } from "@/components/youtube/voice-select";
import { NativeSelect } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { useCharacters } from "@/hooks/use-misc";
import {
  useCreateProduction,
  useIdeas,
  useProductions,
  useStyles,
  useTemplates,
  useYoutubeChannels,
} from "@/hooks/use-youtube";
import { api } from "@/lib/api";
import { formatCredits, formatDate } from "@/lib/format";
import type { Quote } from "@/lib/types";
import { useQuery, useQueryClient } from "@tanstack/react-query";

const MODES = [
  { key: "automatic", label: "Automático", desc: "A IA faz tudo usando o molde: roteiro, cenas, narração, montagem, thumbnail e metadados. Você revisa o resultado." },
  { key: "assisted", label: "Assistido", desc: "A IA executa as etapas e pede sua aprovação nos pontos importantes (roteiro antes de produzir)." },
  { key: "custom", label: "Personalizado", desc: "Você controla cada etapa: roteiro, cenas, prompts, narração, mídias, transições e legendas." },
] as const;
const DURATIONS = [60, 180, 300, 480, 600, 900, 1200];
const LANGS: [string, string][] = [["pt-BR", "Português (Brasil)"], ["en-US", "Inglês (EUA)"], ["es", "Espanhol"], ["pt-PT", "Português (Portugal)"]];
const VISUALS: [string, string][] = [["", "Do molde/estilo"], ["realista", "Realista"], ["cinematografico", "Cinematográfico"], ["ilustrado", "Ilustrado"],
  ["anime", "Anime"], ["3d", "3D"], ["minimalista", "Minimalista"], ["colagem", "Colagem"], ["pixel_art", "Pixel art"]];
const TONES: [string, string][] = [["", "Do molde"], ["serio", "Sério"], ["informativo", "Informativo"], ["didatico", "Educativo"], ["misterioso", "Misterioso"],
  ["dramatico", "Emocionante"], ["humoristico", "Divertido"], ["inspirador", "Inspirador"], ["descontraido", "Descontraído"]];
const STEPS = ["Modo", "Canal", "Molde", "Estilo", "Tema", "Duração", "Idioma", "Voz", "Estilo visual", "Parâmetros", "Resumo"];

type Form = {
  mode: string; channel_id: string; template_id: string; style_key: string; idea_id: string; theme: string; duration_seconds: number;
  language: string; voice: string; speech_rate: number; visual_style: string; tone: string; aspect: string; character_ids: string[]; extra: string;
};

function fmtDur(s: number) {
  return s >= 60 ? `${Math.round(s / 60)} min` : `${s} s`;
}

function Wizard({ onCancel }: { onCancel: () => void }) {
  const router = useRouter();
  const qs = useSearchParams();
  const channels = useYoutubeChannels();
  const templates = useTemplates();
  const styles = useStyles();
  const ideas = useIdeas();
  const characters = useCharacters();
  const create = useCreateProduction();
  const [step, setStep] = React.useState(0);
  const [f, setF] = React.useState<Form>({
    mode: "assisted", channel_id: "", template_id: "", style_key: "", idea_id: qs?.get("ideia") ?? "", theme: "", duration_seconds: 480,
    language: "pt-BR", voice: "", speech_rate: 1, visual_style: "", tone: "", aspect: "", character_ids: [], extra: "",
  });
  const set = (p: Partial<Form>) => setF((o) => ({ ...o, ...p }));
  const quote = useQuery({
    queryKey: ["youtube", "production-estimate", f.duration_seconds],
    queryFn: () => api<Quote>("/youtube/productions/estimate", { query: { duration_seconds: f.duration_seconds } }),
    enabled: step >= 10,
  });
  const activeChannels = (channels.data?.items ?? []).filter((c) => c.status !== "disconnected");
  const tplList = templates.data?.items ?? [];
  const channelTemplates = f.channel_id ? tplList.filter((t) => t.channel_ids.includes(f.channel_id)) : tplList;
  const chosenTemplate = tplList.find((t) => t.id === f.template_id);
  const styleList = [...(styles.data?.custom ?? []).filter((s) => s.status === "ready"), ...(styles.data?.builtin ?? [])];
  const savedIdeas = (ideas.data?.items ?? []).filter((i) => i.status !== "archived");
  const idea = savedIdeas.find((i) => i.id === f.idea_id);
  const canNext = step !== 4 || f.theme.trim().length >= 3 || !!f.idea_id;

  async function submit() {
    try {
      const p = await create.mutateAsync({
        mode: f.mode, channel_id: f.channel_id || null, template_id: f.template_id || null, style_key: f.style_key || null,
        idea_id: f.idea_id || null, theme: f.theme, duration_seconds: f.duration_seconds, language: f.language, voice: f.voice,
        speech_rate: f.speech_rate, visual_style: f.visual_style || null, tone: f.tone || null, aspect: f.aspect || null,
        character_ids: f.character_ids, extra: f.extra,
      });
      toast.success("Produção criada.");
      router.push(`/app/youtube/produzir/${p.id}${f.mode === "automatic" ? "?iniciar=1" : ""}`);
    } catch (e) {
      toast.error("Não foi possível criar a produção", errorMessage(e));
    }
  }

  const summary: [string, string][] = [
    ["Modo", MODES.find((m) => m.key === f.mode)?.label ?? f.mode],
    ["Canal", activeChannels.find((c) => c.id === f.channel_id)?.title ?? "Nenhum"],
    ["Molde", chosenTemplate?.name ?? "Padrão da CLIPIA"],
    ["Estilo", styleList.find((s) => s.key === f.style_key)?.label ?? (chosenTemplate ? "Do molde" : "Nenhum")],
    ["Tema", f.theme || idea?.topic || idea?.title || "—"],
    ["Duração", fmtDur(f.duration_seconds)],
    ["Idioma", LANGS.find(([k]) => k === f.language)?.[1] ?? f.language],
    ["Voz", `${f.voice || "Do molde"} · ${f.speech_rate.toFixed(2)}x`],
    ["Estilo visual", VISUALS.find(([k]) => k === f.visual_style)?.[1] ?? f.visual_style],
    ["Formato", f.aspect || "Do molde"],
    ["Tom", TONES.find(([k]) => k === f.tone)?.[1] ?? "Do molde"],
  ];

  return (
    <div className="space-y-5">
      <button type="button" onClick={onCancel} className="inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-fg"><ArrowLeft className="size-4" />Voltar às produções</button>
      <ol className="flex flex-wrap gap-1.5">
        {STEPS.map((s, i) => (
          <li key={s}>
            <button type="button" disabled={i > step} onClick={() => setStep(i)}
              className={`rounded-full border px-3 py-1 text-xs transition ${i === step ? "border-brand bg-card-2 text-fg" : i < step ? "border-line text-fg" : "border-line/50 text-fg-muted"}`}>
              {i + 1}. {s}
            </button>
          </li>
        ))}
      </ol>
      <section className="rounded-2xl border border-line bg-card p-6">
        {step === 0 && (
          <div className="grid gap-3 md:grid-cols-3">
            {MODES.map((m) => (
              <button key={m.key} type="button" onClick={() => set({ mode: m.key })}
                className={`rounded-xl border p-4 text-left transition ${f.mode === m.key ? "border-brand bg-card-2" : "border-line hover:border-[#3a3a3a]"}`}>
                <p className="font-semibold">{m.label}</p>
                <p className="mt-1 text-xs text-fg-muted">{m.desc}</p>
              </button>
            ))}
          </div>
        )}
        {step === 1 && (
          <div className="space-y-2">
            <Label>Canal de destino</Label>
            <NativeSelect value={f.channel_id} onChange={(e) => { const cid = e.target.value; set({ channel_id: cid, template_id: tplList.find((t) => cid && t.default_for_channel_ids.includes(cid))?.id ?? "" }); }}>
              <option value="">Nenhum (decidir depois)</option>
              {activeChannels.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
            </NativeSelect>
            {!activeChannels.length && <p className="text-xs text-fg-muted">Nenhum canal conectado. <Link className="text-brand-light underline" href="/app/youtube/canais">Conectar canal</Link></p>}
          </div>
        )}
        {step === 2 && (
          <div className="space-y-2">
            <Label>Molde</Label>
            <NativeSelect value={f.template_id} onChange={(e) => set({ template_id: e.target.value })}>
              <option value="">Padrão da CLIPIA</option>
              {channelTemplates.map((t) => <option key={t.id} value={t.id}>{t.name}{t.is_default ? " (padrão)" : ""}</option>)}
            </NativeSelect>
            <p className="text-xs text-fg-muted">O molde define tom, estrutura do roteiro, legendas e identidade visual. <Link className="text-brand-light underline" href="/app/youtube/moldes">Gerenciar moldes</Link></p>
          </div>
        )}
        {step === 3 && (
          <div className="space-y-2">
            <Label>Estilo de edição</Label>
            <NativeSelect value={f.style_key} onChange={(e) => set({ style_key: e.target.value })}>
              <option value="">{chosenTemplate ? "Usar o estilo do molde" : "Nenhum"}</option>
              {styleList.map((s) => <option key={s.key} value={s.key}>{s.label}{s.builtin ? "" : " (personalizado)"}</option>)}
            </NativeSelect>
            <p className="text-xs text-fg-muted"><Link className="text-brand-light underline" href="/app/youtube/estilos">Ver a biblioteca de estilos</Link></p>
          </div>
        )}
        {step === 4 && (
          <div className="space-y-4">
            <div className="space-y-2">
              <Label>Ideia salva (opcional)</Label>
              <NativeSelect value={f.idea_id} onChange={(e) => set({ idea_id: e.target.value })}>
                <option value="">Nenhuma</option>
                {savedIdeas.map((i) => <option key={i.id} value={i.id}>{i.title}</option>)}
              </NativeSelect>
            </div>
            <div className="space-y-2">
              <Label>Tema do vídeo</Label>
              <Textarea rows={3} maxLength={500} value={f.theme} onChange={(e) => set({ theme: e.target.value })}
                placeholder={idea ? `Se vazio, usa a ideia: ${idea.topic || idea.title}` : "Ex.: Os maiores mistérios ainda sem resposta sobre Marte"} />
            </div>
          </div>
        )}
        {step === 5 && (
          <div className="space-y-2">
            <Label>Duração desejada</Label>
            <div className="flex flex-wrap gap-2">
              {DURATIONS.map((d) => (
                <button key={d} type="button" onClick={() => set({ duration_seconds: d })}
                  className={`rounded-lg border px-4 py-2 text-sm ${f.duration_seconds === d ? "border-brand bg-card-2" : "border-line text-fg-muted hover:text-fg"}`}>{fmtDur(d)}</button>
              ))}
            </div>
          </div>
        )}
        {step === 6 && (
          <div className="space-y-2">
            <Label>Idioma do vídeo</Label>
            <NativeSelect value={f.language} onChange={(e) => set({ language: e.target.value })}>
              {LANGS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </NativeSelect>
          </div>
        )}
        {step === 7 && (
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label>Voz</Label>
              <VoiceSelect value={f.voice} language={f.language} onChange={(v) => set({ voice: v })} emptyLabel="Do molde" placeholder="Ex.: feminina, calma (vazio = do molde)" />
            </div>
            <div className="space-y-2">
              <Label>Velocidade: {f.speech_rate.toFixed(2)}x</Label>
              <input type="range" min={0.5} max={2} step={0.05} value={f.speech_rate} onChange={(e) => set({ speech_rate: Number(e.target.value) })} className="w-full accent-[var(--color-brand)]" />
            </div>
            <p className="text-xs text-fg-muted sm:col-span-2">Você poderá ouvir uma prévia e trocar a voz na produção.</p>
          </div>
        )}
        {step === 8 && (
          <div className="space-y-2">
            <Label>Estilo visual</Label>
            <NativeSelect value={f.visual_style} onChange={(e) => set({ visual_style: e.target.value })}>
              {VISUALS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </NativeSelect>
          </div>
        )}
        {step === 9 && (
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label>Formato</Label>
              <NativeSelect value={f.aspect} onChange={(e) => set({ aspect: e.target.value })}>
                <option value="">Do molde</option><option value="16:9">16:9 (vídeo)</option><option value="9:16">9:16 (Shorts)</option><option value="1:1">1:1</option>
              </NativeSelect>
            </div>
            <div className="space-y-2">
              <Label>Tom do roteiro</Label>
              <NativeSelect value={f.tone} onChange={(e) => set({ tone: e.target.value })}>
                {TONES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </NativeSelect>
            </div>
            <div className="space-y-2 sm:col-span-2">
              <Label>Personagens recorrentes (consistência visual)</Label>
              <div className="flex flex-wrap gap-2">
                {(characters.data ?? []).map((c) => {
                  const on = f.character_ids.includes(c.id);
                  return (
                    <button key={c.id} type="button" aria-pressed={on}
                      onClick={() => set({ character_ids: on ? f.character_ids.filter((x) => x !== c.id) : [...f.character_ids, c.id].slice(0, 6) })}
                      className={`rounded-full border px-3 py-1 text-xs ${on ? "border-brand bg-card-2" : "border-line text-fg-muted"}`}>{c.name}</button>
                  );
                })}
                {!characters.data?.length && <span className="text-xs text-fg-muted">Nenhum personagem criado (opcional).</span>}
              </div>
            </div>
            <div className="space-y-2 sm:col-span-2">
              <Label>Instruções adicionais</Label>
              <Textarea rows={3} maxLength={2000} value={f.extra} onChange={(e) => set({ extra: e.target.value })} placeholder="Ex.: citar apenas fatos verificáveis, terminar com uma pergunta ao público" />
            </div>
          </div>
        )}
        {step === 10 && (
          <div className="grid gap-6 md:grid-cols-2">
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
              {summary.map(([k, v]) => (<React.Fragment key={k}><dt className="text-fg-muted">{k}</dt><dd className="truncate">{v}</dd></React.Fragment>))}
            </dl>
            <div className="rounded-xl border border-line bg-bg p-4">
              <p className="mb-2 text-sm font-semibold">Custo estimado em créditos</p>
              {quote.isLoading ? <Skeleton className="h-24" /> : quote.data ? (
                <>
                  <ul className="space-y-1 text-sm">
                    {quote.data.breakdown.map((b, i) => <li key={i} className="flex justify-between gap-2"><span className="text-fg-muted">{String(b.item)}</span><span>{String(b.credits)}</span></li>)}
                  </ul>
                  <p className="mt-3 flex justify-between border-t border-line pt-2 font-semibold"><span>Total estimado</span><span>{formatCredits(quote.data.credits)}</span></p>
                  <p className="mt-1 text-xs text-fg-muted">Saldo: {formatCredits(quote.data.balance)}.{f.mode !== "automatic" && " Nos modos assistido e personalizado cada etapa é cobrada só quando você a executa, com o custo exibido antes."}</p>
                  {!quote.data.sufficient && f.mode === "automatic" && <p className="mt-2 text-xs text-amber-400">Saldo insuficiente para o modo automático. <Link href="/app/creditos" className="font-medium text-brand-light underline">Comprar créditos</Link></p>}
                </>
              ) : <ErrorAlert error={quote.error} />}
            </div>
          </div>
        )}
      </section>
      <div className="flex justify-between">
        <Button variant="outline" disabled={step === 0} onClick={() => setStep((s) => s - 1)}><ArrowLeft className="size-4" />Voltar</Button>
        {step < 10 ? (
          <Button disabled={!canNext} onClick={() => setStep((s) => s + 1)}>Próximo<ArrowRight className="size-4" /></Button>
        ) : (
          <Button loading={create.isPending} onClick={submit}><Check className="size-4" />Confirmar produção</Button>
        )}
      </div>
    </div>
  );
}

function ProductionList({ onNew }: { onNew: () => void }) {
  const list = useProductions();
  const qc = useQueryClient();
  const [del, setDel] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  if (list.isError) return <ErrorAlert error={list.error} />;
  const items = list.data?.items ?? [];
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="page-title">Produzir Vídeo</h1>
          <p className="text-sm text-fg-muted">Do tema ao vídeo pronto: roteiro, cenas, narração, montagem, thumbnail e metadados.</p>
        </div>
        <Button onClick={onNew}><Plus className="size-4" />Nova produção</Button>
      </div>
      {list.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-56 rounded-2xl" />)}</div>
      ) : items.length === 0 ? (
        <div className="flex flex-col items-center rounded-2xl border border-dashed border-line bg-card p-10 text-center">
          <Clapperboard className="mb-3 size-8 text-brand-light" />
          <p className="font-medium">Nenhuma produção ainda</p>
          <p className="mb-4 max-w-md text-sm text-fg-muted">Escolha canal, molde e tema; a CLIPIA cuida do restante.</p>
          <Button onClick={onNew}><Wand2 className="size-4" />Começar uma produção</Button>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((p) => (
            <div key={p.id} className="lift group relative overflow-hidden rounded-2xl border border-line-soft bg-card">
              <Link href={`/app/youtube/produzir/${p.id}`} className="block">
                <div className="flex aspect-video items-center overflow-hidden justify-center bg-gradient-to-br from-card-2 to-bg-alt">
                  {p.thumbnail_url
                    // eslint-disable-next-line @next/next/no-img-element
                    ? <img src={p.thumbnail_url} alt="" className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-[1.04]" />
                    : <Sparkles className="size-9 text-fg-subtle" />}
                </div>
                <div className="space-y-2 p-4">
                  <p className="truncate text-[15px] font-semibold tracking-tight">{p.title}</p>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <ProjectStatusBadge status={p.status} />
                    <Badge variant="secondary">{MODES.find((m) => m.key === p.mode)?.label}</Badge>
                    <Badge variant="secondary">{fmtDur(p.duration_seconds)} · {p.aspect}</Badge>
                  </div>
                  <p className="text-xs text-fg-muted">{p.updated_at ? formatDate(p.updated_at) : ""}</p>
                </div>
              </Link>
              <Button variant="ghost" size="icon" aria-label="Excluir produção" className="absolute right-2 top-2 bg-black/40 opacity-100 transition sm:opacity-0 sm:group-hover:opacity-100 focus:opacity-100"
                onClick={() => setDel(p.id)}><Trash2 className="size-4" /></Button>
            </div>
          ))}
        </div>
      )}
      <ConfirmDialog open={!!del} onOpenChange={(v) => !v && setDel(null)} title="Excluir produção?" description="A produção e seus arquivos deixam de aparecer no Estúdio."
        confirmLabel="Excluir" destructive loading={busy} onConfirm={async () => {
          setBusy(true);
          try {
            await api(`/youtube/productions/${del}`, { method: "DELETE" });
            toast.success("Produção excluída.");
            qc.invalidateQueries({ queryKey: ["youtube"] });
            setDel(null);
          } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
        }} />
    </div>
  );
}

function ProduzirInner() {
  const qs = useSearchParams();
  const [wizard, setWizard] = React.useState(qs?.get("nova") === "1" || !!qs?.get("ideia"));
  return wizard ? <Wizard onCancel={() => setWizard(false)} /> : <ProductionList onNew={() => setWizard(true)} />;
}

export default function ProduzirPage() {
  return (
    <React.Suspense fallback={<Skeleton className="h-64 rounded-2xl" />}>
      <ProduzirInner />
    </React.Suspense>
  );
}
