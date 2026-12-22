"use client";
import * as React from "react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import {
  AlertTriangle, ArrowDown, ArrowLeft, ArrowUp, Check, CheckCircle2, Copy, Film, ImagePlus, Music, Play, Plus, RefreshCw, Save,
  Send, Sparkles, Trash2, Upload, Wand2,
} from "lucide-react";
import { ErrorAlert, errorMessage } from "@/components/api-error";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ProjectStatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { VoiceSelect } from "@/components/youtube/voice-select";
import { NativeSelect } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { SwitchField } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { JOB_TYPE_LABEL } from "@/lib/constants";
import { CostedJobButton, useAct } from "@/components/youtube/production-ui";
import { ProductionIntegrations } from "@/components/youtube/production-integrations";
import { useCreatePublication, useProduction, useProductionUpload } from "@/hooks/use-youtube";
import { api } from "@/lib/api";
import type { Production, ProductionScene, ProductionThumb } from "@/lib/types";

const MODE_LABEL: Record<string, string> = { automatic: "Automático", assisted: "Assistido", custom: "Personalizado" };
const SECTION_LABEL: Record<string, string> = {
  hook: "Gancho inicial", intro: "Introdução", context: "Contextualização", development: "Desenvolvimento", retention: "Momentos de retenção",
  transitions: "Transições", conclusion: "Conclusão", cta: "CTA",
};
const CHECK_LABEL: Record<string, string> = {
  coherence: "Coerência", repetition: "Repetições", continuity: "Continuidade", clarity: "Clareza", duration: "Adequação à duração",
  structure: "Estrutura narrativa", template: "Consistência com o molde",
};
const TOOLS: [string, string, string][] = [
  ["regenerate", "Regenerar roteiro", ""], ["expand", "Expandir trecho", "Qual trecho expandir?"], ["summarize", "Resumir", ""],
  ["change_tone", "Alterar tom", "Novo tom (ex.: divertido)"], ["change_language", "Alterar idioma", "Idioma (ex.: en-US)"],
  ["change_duration", "Alterar duração", "Nova duração em segundos"], ["improve_intro", "Melhorar introdução", ""],
  ["new_hooks", "Criar novo gancho", ""], ["create_cta", "Criar CTA", ""], ["check_repetitions", "Verificar repetições", ""],
  ["grammar", "Revisar gramática", ""], ["adapt_audience", "Adaptar para outro público", "Novo público"],
];
const MEDIA: [string, string][] = [["image", "Imagem estática"], ["video", "Animação (Criar Vídeo 3D)"], ["character", "Personagem"], ["environment", "Ambiente"],
  ["graphic", "Gráfico"], ["animated_text", "Texto animado"], ["upload", "Material enviado"]];
const TRANS: [string, string][] = [["corte_seco", "Corte seco"], ["fade", "Fade"], ["zoom", "Zoom"], ["deslize", "Deslize"], ["glitch", "Glitch"],
  ["whip_pan", "Whip pan"], ["dinamicas", "Dinâmicas"]];
const DIRTY: Record<string, string> = { scene_image: "Imagem pendente", render: "Atualizar vídeo" };

function Section({ title, children, actions }: { title: string; children: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-card p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[17px] font-semibold tracking-tight">{title}</h2>
        {actions}
      </div>
      {children}
    </section>
  );
}

// ---------- Roteiro ----------
function ScriptTab({ p }: { p: Production }) {
  const { run, pending } = useAct(p.id);
  const [title, setTitle] = React.useState(p.script?.title ?? "");
  const [summary, setSummary] = React.useState(p.script?.summary ?? "");
  const [sections, setSections] = React.useState(p.script?.sections ?? []);
  const [tool, setTool] = React.useState("grammar");
  const [instruction, setInstruction] = React.useState("");
  const busy = !!p.running_job;
  if (!p.script) {
    return (
      <Section title="Roteiro">
        <p className="mb-4 text-sm text-fg-muted">A IA escreve um roteiro com gancho, introdução, contextualização, desenvolvimento, momentos de retenção, transições, conclusão e CTA, respeitando a duração e o molde.</p>
        <CostedJobButton productionId={p.id} step="script" path="/script" label="Gerar roteiro" icon={<Sparkles className="size-4" />} disabled={busy} />
      </Section>
    );
  }
  const q = p.script.quality;
  const approved = !!p.settings.approvals?.script;
  const hint = TOOLS.find((t) => t[0] === tool)?.[2];
  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_320px]">
      <Section title="Roteiro" actions={
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" disabled={pending || busy} onClick={() => run("/script", { method: "PUT", body: { title, summary, sections }, ok: "Roteiro salvo." })}><Save className="size-3.5" />Salvar</Button>
          {p.mode !== "automatic" && (approved
            ? <Badge variant="success"><CheckCircle2 className="mr-1 size-3" />Aprovado</Badge>
            : <Button size="sm" disabled={pending || busy} onClick={() => run("/approve", { body: { step: "script" }, ok: "Roteiro aprovado." })}><Check className="size-3.5" />Aprovar roteiro</Button>)}
        </div>}>
        <div className="space-y-4">
          <div className="space-y-1.5"><Label>Título</Label><Input value={title} maxLength={160} onChange={(e) => setTitle(e.target.value)} /></div>
          <div className="space-y-1.5"><Label>Resumo</Label><Textarea rows={2} maxLength={1000} value={summary} onChange={(e) => setSummary(e.target.value)} /></div>
          {sections.map((s, i) => (
            <div key={`${s.key}-${i}`} className="space-y-1.5">
              <Label>{SECTION_LABEL[s.key] ?? s.key}</Label>
              <Textarea rows={3} maxLength={3000} value={s.text} onChange={(e) => setSections(sections.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))} />
            </div>
          ))}
          <p className="text-xs text-fg-muted">A narração de cada cena é editada na aba Cenas.</p>
        </div>
      </Section>
      <div className="space-y-5">
        <Section title="Ferramentas de IA">
          <div className="space-y-3">
            <NativeSelect value={tool} onChange={(e) => setTool(e.target.value)}>
              {TOOLS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </NativeSelect>
            {hint && <Input value={instruction} maxLength={1000} placeholder={hint} onChange={(e) => setInstruction(e.target.value)} />}
            <CostedJobButton productionId={p.id} step="tool" path="/script/tool" body={{ action: tool, instruction }} size="sm" variant="outline"
              label={TOOLS.find((t) => t[0] === tool)?.[1] ?? "Aplicar"} icon={<Wand2 className="size-3.5" />} disabled={busy || (!!hint && !instruction.trim())} />
          </div>
        </Section>
        {q && (
          <Section title="Controle de qualidade">
            <ul className="space-y-2 text-sm">
              {q.checks.map((c) => (
                <li key={c.key} className="flex gap-2">
                  {c.ok ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-400" /> : <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-400" />}
                  <span><b className="font-medium">{CHECK_LABEL[c.key] ?? c.key}.</b> <span className="text-fg-muted">{c.note}</span></span>
                </li>
              ))}
            </ul>
            {q.factual_claims?.length > 0 && (
              <div className="mt-4 rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 text-xs">
                <p className="mb-1 font-semibold text-amber-300">Confira estas afirmações em fontes confiáveis antes de publicar:</p>
                <ul className="list-disc space-y-0.5 pl-4">{q.factual_claims.map((c, i) => <li key={i}>{c}</li>)}</ul>
              </div>
            )}
          </Section>
        )}
      </div>
    </div>
  );
}

// ---------- Cenas ----------
function SceneCard({ p, sc, first, last }: { p: Production; sc: ProductionScene; first: boolean; last: boolean }) {
  const { run, pending } = useAct(p.id);
  const upload = useProductionUpload(p.id);
  const fileRef = React.useRef<HTMLInputElement>(null);
  const [d, setD] = React.useState(sc);
  const [del, setDel] = React.useState(false);
  const busy = !!p.running_job || pending;
  const ids = p.scenes.map((s) => s.id);
  const move = (dir: -1 | 1) => {
    const i = ids.indexOf(sc.id);
    const n = [...ids];
    [n[i], n[i + dir]] = [n[i + dir], n[i]];
    void run("/scenes/order", { method: "PUT", body: { ids: n } });
  };
  const changed = JSON.stringify([d.title, d.narration, d.caption, d.visual_prompt, d.duration_seconds, d.media_type, d.transition])
    !== JSON.stringify([sc.title, sc.narration, sc.caption, sc.visual_prompt, sc.duration_seconds, sc.media_type, sc.transition]);
  return (
    <div className="min-w-0 rounded-2xl border border-line-soft bg-card p-4 sm:p-5">
      <div className="grid gap-5 md:grid-cols-[260px_minmax(0,1fr)] xl:grid-cols-1">
        <div className="space-y-2">
          <div className="relative flex aspect-video items-center justify-center overflow-hidden rounded-xl border border-line bg-bg">
            {sc.video_url ? <video src={sc.video_url} poster={sc.image_url ?? undefined} muted loop playsInline autoPlay className="h-full w-full object-cover" aria-label={`Animação 3D da cena ${sc.index + 1}`} />
              // eslint-disable-next-line @next/next/no-img-element
              : sc.image_url ? <img src={sc.image_url} alt={`Cena ${sc.index + 1}`} className="h-full w-full object-cover" /> : <ImagePlus className="size-6 text-fg-muted" />}
            <span className="absolute left-2 top-2 rounded-full bg-black/70 px-2 py-0.5 text-xs font-medium">#{sc.index + 1}</span>
          </div>
          <div className="flex flex-wrap gap-1">{sc.dirty.map((x) => <Badge key={x} variant="warning">{DIRTY[x] ?? x}</Badge>)}</div>
          <div className="flex flex-wrap gap-1.5">
            {sc.media_type !== "upload" && (
              <CostedJobButton productionId={p.id} step="scene_image" sceneId={sc.id} path={`/scenes/${sc.id}/regenerate`} size="sm" variant="outline"
                label={sc.image_url ? "Regenerar" : "Gerar imagem"} icon={<RefreshCw className="size-3.5" />} disabled={busy || changed}
                description="Gera uma nova imagem só para esta cena; o restante do vídeo não é refeito." />
            )}
            <input ref={fileRef} type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) upload.mutate({ path: `/scenes/${sc.id}/media`, file: f }, { onSuccess: () => toast.success("Mídia substituída."), onError: (er) => toast.error(errorMessage(er)) });
              e.target.value = "";
            }} />
            <Button size="sm" variant="outline" disabled={busy || upload.isPending} onClick={() => fileRef.current?.click()}><Upload className="size-3.5" />Substituir mídia</Button>
          </div>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1 sm:col-span-2"><Label>Título</Label><Input value={d.title ?? ""} maxLength={120} onChange={(e) => setD({ ...d, title: e.target.value })} /></div>
          <div className="space-y-1 sm:col-span-2"><Label>Narração</Label><Textarea rows={3} maxLength={2000} value={d.narration ?? ""} onChange={(e) => setD({ ...d, narration: e.target.value })} /></div>
          <div className="space-y-1 sm:col-span-2"><Label>Legenda</Label><Textarea rows={2} maxLength={2000} value={d.caption ?? ""} onChange={(e) => setD({ ...d, caption: e.target.value })} /></div>
          <div className="space-y-1 sm:col-span-2"><Label>Prompt visual</Label><Textarea rows={2} maxLength={1500} value={d.visual_prompt ?? ""} onChange={(e) => setD({ ...d, visual_prompt: e.target.value })} /></div>
          <div className="space-y-1"><Label>Tipo de mídia</Label>
            <NativeSelect value={d.media_type} onChange={(e) => setD({ ...d, media_type: e.target.value })}>{MEDIA.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</NativeSelect></div>
          <div className="space-y-1"><Label>Transição</Label>
            <NativeSelect value={d.transition} onChange={(e) => setD({ ...d, transition: e.target.value })}>{TRANS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</NativeSelect></div>
          <div className="space-y-1"><Label>Duração (s)</Label><Input type="number" min={1} max={60} step={0.5} value={d.duration_seconds ?? 5} onChange={(e) => setD({ ...d, duration_seconds: Number(e.target.value) })} /></div>
          <div className="flex items-end justify-end gap-1.5">
            <Button size="icon" variant="ghost" aria-label="Mover para cima" disabled={busy || first} onClick={() => move(-1)}><ArrowUp className="size-4" /></Button>
            <Button size="icon" variant="ghost" aria-label="Mover para baixo" disabled={busy || last} onClick={() => move(1)}><ArrowDown className="size-4" /></Button>
            <Button size="icon" variant="ghost" aria-label="Duplicar cena" disabled={busy} onClick={() => run(`/scenes/${sc.id}/duplicate`, { ok: "Cena duplicada." })}><Copy className="size-4" /></Button>
            <Button size="icon" variant="ghost" aria-label="Adicionar cena depois" disabled={busy} onClick={() => run("/scenes", { body: { after_id: sc.id }, ok: "Cena adicionada." })}><Plus className="size-4" /></Button>
            <Button size="icon" variant="ghost" aria-label="Excluir cena" disabled={busy || (first && last)} onClick={() => setDel(true)}><Trash2 className="size-4" /></Button>
          </div>
          {changed && (
            <div className="flex justify-end gap-2 sm:col-span-2">
              <Button size="sm" variant="ghost" onClick={() => setD(sc)}>Descartar</Button>
              <Button size="sm" disabled={busy} onClick={() => run(`/scenes/${sc.id}`, {
                method: "PATCH", ok: "Cena salva.",
                body: { title: d.title, narration: d.narration, caption: d.caption, visual_prompt: d.visual_prompt, duration_seconds: d.duration_seconds,
                  media_type: d.media_type, transition: d.transition },
              })}><Save className="size-3.5" />Salvar cena</Button>
            </div>
          )}
        </div>
      </div>
      <ConfirmDialog open={del} onOpenChange={setDel} title={`Excluir a cena ${sc.index + 1}?`} confirmLabel="Excluir" destructive loading={pending}
        onConfirm={async () => { if (await run(`/scenes/${sc.id}`, { method: "DELETE", ok: "Cena excluída." })) setDel(false); }} />
    </div>
  );
}

function ScenesTab({ p }: { p: Production }) {
  if (!p.scenes.length) return <Section title="Cenas"><p className="text-sm text-fg-muted">Gere o roteiro para dividir o vídeo em cenas.</p></Section>;
  const total = p.scenes.reduce((a, s) => a + (s.duration_seconds ?? 0), 0);
  return (
    <div className="space-y-3">
      <p className="text-sm text-fg-muted">{p.scenes.length} cenas · {Math.round(total)} s. Alterar uma cena não obriga a refazer o vídeo inteiro: só ela é reprocessada.</p>
      <div className="grid gap-4 xl:grid-cols-2">
      {p.scenes.map((sc, i) => <SceneCard key={`${sc.id}:${JSON.stringify(sc)}`} p={p} sc={sc} first={i === 0} last={i === p.scenes.length - 1} />)}
      </div>
    </div>
  );
}

// ---------- Áudio ----------
function AudioTab({ p }: { p: Production }) {
  const { run, pending } = useAct(p.id);
  const upload = useProductionUpload(p.id);
  const fileRef = React.useRef<HTMLInputElement>(null);
  const [voice, setVoice] = React.useState(String(p.brief.voice ?? ""));
  const [rate, setRate] = React.useState(Number(p.brief.speech_rate ?? 1));
  const [lang, setLang] = React.useState(String(p.brief.language ?? p.settings.language ?? "pt-BR"));
  const [mus, setMus] = React.useState({ volume: p.music?.volume ?? 20, fade_in: p.music?.fade_in ?? 2, fade_out: p.music?.fade_out ?? 3 });
  const [preview, setPreview] = React.useState<{ url: string | null; message: string | null } | null>(null);
  const [loadingPrev, setLoadingPrev] = React.useState(false);
  const busy = !!p.running_job || pending;
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Section title="Narração">
        <div className="space-y-4">
          <div className="space-y-1.5"><Label>Voz</Label><VoiceSelect value={voice} language={lang} onChange={setVoice} emptyLabel="Padrão do idioma" placeholder="Ex.: feminina, calma" /></div>
          <div className="space-y-1.5"><Label>Idioma</Label>
            <NativeSelect value={lang} onChange={(e) => setLang(e.target.value)}>
              <option value="pt-BR">Português (Brasil)</option><option value="pt-PT">Português (Portugal)</option><option value="en-US">Inglês (EUA)</option><option value="es">Espanhol</option>
            </NativeSelect></div>
          <div className="space-y-1.5"><Label>Velocidade: {rate.toFixed(2)}x</Label>
            <input type="range" min={0.5} max={2} step={0.05} value={rate} onChange={(e) => setRate(Number(e.target.value))} className="w-full accent-[var(--color-brand)]" /></div>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={busy} onClick={() => run("/audio", { method: "PATCH", body: { voice, speech_rate: rate, language: lang }, ok: "Narração atualizada." })}><Save className="size-3.5" />Salvar</Button>
            <Button size="sm" variant="outline" disabled={loadingPrev} onClick={async () => {
              setLoadingPrev(true);
              try { setPreview(await api(`/youtube/productions/${p.id}/voice-preview`, { method: "POST" })); } catch (e) { toast.error(errorMessage(e)); } finally { setLoadingPrev(false); }
            }}><Play className="size-3.5" />Pré-visualizar voz</Button>
          </div>
          {preview?.url && <audio controls src={preview.url} className="w-full" />}
          {preview && !preview.url && <p className="text-xs text-fg-muted">{preview.message}</p>}
          <p className="text-xs text-fg-muted">A narração é sincronizada com as cenas e as legendas no momento do render. Só cenas com texto ou voz alterados são regeradas e cobradas.</p>
        </div>
      </Section>
      <Section title="Trilha sonora">
        <div className="space-y-4">
          <p className="text-xs text-fg-muted">Envie apenas música própria, licenciada ou com autorização de uso.</p>
          <input ref={fileRef} type="file" hidden accept="audio/mpeg,audio/wav,audio/x-wav,audio/mp4,audio/x-m4a,audio/aac,audio/ogg" onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) upload.mutate({ path: "/music", file: f }, { onSuccess: () => toast.success("Trilha enviada."), onError: (er) => toast.error(errorMessage(er)) });
            e.target.value = "";
          }} />
          {p.music ? (
            <div className="space-y-3">
              <p className="flex items-center gap-2 text-sm"><Music className="size-4 text-brand-light" />{p.music.filename || "Trilha enviada"}</p>
              {p.music.url && <audio controls src={p.music.url} className="w-full" />}
              <div className="space-y-1.5"><Label>Volume: {mus.volume}%</Label><input type="range" min={0} max={100} value={mus.volume} onChange={(e) => setMus({ ...mus, volume: Number(e.target.value) })} className="w-full accent-[var(--color-brand)]" /></div>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5"><Label>Fade in (s)</Label><Input type="number" min={0} max={10} step={0.5} value={mus.fade_in} onChange={(e) => setMus({ ...mus, fade_in: Number(e.target.value) })} /></div>
                <div className="space-y-1.5"><Label>Fade out (s)</Label><Input type="number" min={0} max={10} step={0.5} value={mus.fade_out} onChange={(e) => setMus({ ...mus, fade_out: Number(e.target.value) })} /></div>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" disabled={busy} onClick={() => run("/audio", { method: "PATCH", body: { music_volume: mus.volume, music_fade_in: mus.fade_in, music_fade_out: mus.fade_out }, ok: "Trilha ajustada." })}><Save className="size-3.5" />Salvar</Button>
                <Button size="sm" variant="outline" disabled={busy || upload.isPending} onClick={() => fileRef.current?.click()}>Trocar</Button>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => run("/audio", { method: "PATCH", body: { remove_music: true }, ok: "Trilha removida." })}>Remover</Button>
              </div>
            </div>
          ) : (
            <Button variant="outline" disabled={busy || upload.isPending} loading={upload.isPending} onClick={() => fileRef.current?.click()}><Upload className="size-4" />Enviar trilha</Button>
          )}
        </div>
      </Section>
    </div>
  );
}

// ---------- Vídeo ----------
function SendToQueue({ productionId, needsRender }: { productionId: string; needsRender: boolean }) {
  const create = useCreatePublication();
  const router = useRouter();
  return (
    <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4">
      <Button size="sm" variant="outline" loading={create.isPending} onClick={() => create.mutate(productionId, {
        onSuccess: () => { toast.success("Vídeo adicionado à fila como rascunho."); router.push("/app/youtube/publicacoes"); },
        onError: (e) => toast.error("Não foi possível enviar para a fila", errorMessage(e)),
      })}><Send className="size-3.5" />Enviar para a fila de publicação</Button>
      <span className="text-xs text-fg-muted">{needsRender ? "Atualize o vídeo antes, para enviar a versão mais recente. " : ""}Nada é publicado sem a sua confirmação.</span>
    </div>
  );
}

const RETRY: Record<string, { step: string; path: string; label: string } | undefined> = {
  yt_auto: { step: "auto", path: "/auto", label: "Tentar produção automática novamente" },
  yt_produce: { step: "produce", path: "/produce", label: "Tentar produzir novamente" },
  yt_script: { step: "script", path: "/script", label: "Gerar roteiro novamente" },
  yt_metadata: { step: "metadata", path: "/metadata", label: "Gerar metadados novamente" },
};

function FailurePanel({ p }: { p: Production }) {
  const f = p.last_failure!;
  const retry = RETRY[f.type];
  return (
    <div role="alert" className="flex flex-col gap-3 rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-sm sm:flex-row sm:items-center sm:justify-between">
      <div>
        <p className="flex items-center gap-2 font-medium text-red-200"><AlertTriangle className="size-4" />{JOB_TYPE_LABEL[f.type] ?? "Etapa"}: não concluída</p>
        <p className="mt-1 text-fg-muted">{f.message}</p>
        <p className="mt-1 text-xs text-fg-muted">
          {f.refund_status === "refunded" ? "Os créditos reservados foram devolvidos integralmente." : "Nenhum crédito foi consumido por esta tentativa, salvo quando o pedido estava incorreto."}
          {" "}O que já foi gerado continua salvo.
        </p>
      </div>
      {retry && (
        <CostedJobButton productionId={p.id} step={retry.step} path={retry.path} label={retry.label} icon={<RefreshCw className="size-4" />}
          variant="outline" disabled={!!p.running_job} />
      )}
    </div>
  );
}

function VideoTab({ p }: { p: Production }) {
  const { run, pending } = useAct(p.id);
  const [exp, setExp] = React.useState(p.settings.export);
  const busy = !!p.running_job || pending;
  const total = p.scenes.reduce((a, s) => a + (s.duration_seconds ?? 0), 0) || 1;
  const blocked = p.mode === "assisted" && !p.settings.approvals?.script;
  return (
    <div className="space-y-5">
      <div className="grid gap-5 lg:grid-cols-[1fr_320px]">
        <Section title="Prévia" actions={p.scenes.length > 0 && (
          <CostedJobButton productionId={p.id} step="produce" path="/produce" label={p.render ? "Atualizar vídeo" : "Produzir vídeo"}
            icon={<Film className="size-4" />} disabled={busy || blocked || !p.needs_render}
            description="Gera os elementos visuais pendentes, a narração das cenas alteradas e monta o vídeo no servidor." />)}>
          {blocked && <p className="mb-3 text-sm text-amber-400">Aprove o roteiro (aba Roteiro) para produzir o vídeo.</p>}
          {!p.render ? (
            <div className="flex aspect-video items-center justify-center rounded-xl border border-dashed border-line bg-bg text-sm text-fg-muted">{p.scenes.length ? "O vídeo ainda não foi produzido." : "Gere o roteiro primeiro."}</div>
          ) : p.render.kind === "render" && p.render.url ? (
            <video key={p.render.id} controls src={p.render.url} className="w-full rounded-xl border border-line bg-black" />
          ) : (
            <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm">
              Prévia de demonstração: o servidor de desenvolvimento não tem FFmpeg, então nenhum vídeo real foi montado. As etapas foram executadas com provedores de demonstração.
            </div>
          )}
          {p.render && p.needs_render && <p className="mt-3 text-xs text-amber-400">Há alterações ainda não aplicadas ao vídeo.</p>}
          {p.render?.kind === "render" && p.render.url && <a href={p.render.url} download className="mt-3 inline-block text-sm text-brand-light underline">Baixar MP4</a>}
          {p.render && <SendToQueue productionId={p.id} needsRender={p.needs_render} />}
          <ProductionIntegrations p={p} />
        </Section>
        <Section title="Exportação">
          <div className="space-y-3">
            <div className="space-y-1.5"><Label>Formato</Label>
              <NativeSelect value={exp.aspect} onChange={(e) => setExp({ ...exp, aspect: e.target.value })}><option value="16:9">16:9</option><option value="9:16">9:16</option><option value="1:1">1:1</option></NativeSelect></div>
            <div className="space-y-1.5"><Label>Resolução</Label>
              <NativeSelect value={exp.height} onChange={(e) => setExp({ ...exp, height: Number(e.target.value) })}><option value={720}>720p</option><option value={1080}>1080p</option></NativeSelect></div>
            <div className="space-y-1.5"><Label>FPS</Label>
              <NativeSelect value={exp.fps} onChange={(e) => setExp({ ...exp, fps: Number(e.target.value) })}>{[24, 25, 30, 60].map((f) => <option key={f} value={f}>{f}</option>)}</NativeSelect></div>
            <div className="space-y-1.5"><Label>Qualidade</Label>
              <NativeSelect value={exp.quality} onChange={(e) => setExp({ ...exp, quality: e.target.value })}><option value="standard">Padrão</option><option value="high">Alta</option></NativeSelect></div>
            <Button size="sm" disabled={busy} onClick={() => run("/export", { method: "PATCH", body: exp, ok: "Exportação configurada." })}><Save className="size-3.5" />Salvar</Button>
            {exp.aspect !== p.aspect && <p className="text-xs text-amber-400">Mudar o formato exige novas imagens das cenas geradas por IA.</p>}
          </div>
        </Section>
      </div>
      {p.scenes.length > 0 && (
        <Section title="Linha do tempo">
          <div className="space-y-2 overflow-x-auto text-[11px]">
            {[
              ["Vídeo", (s: ProductionScene) => s.title ?? `Cena ${s.index + 1}`, "bg-brand/40"],
              ["Narração", (s: ProductionScene) => (s.has_audio ? "voz" : s.narration ? "pendente/silenciosa" : "—"), "bg-sky-500/30"],
              ["Legendas", (s: ProductionScene) => (s.caption ? "legenda" : "—"), "bg-emerald-500/25"],
              ["Transições", (s: ProductionScene) => TRANS.find((t) => t[0] === s.transition)?.[1] ?? s.transition, "bg-amber-500/25"],
            ].map(([name, fn, color]) => (
              <div key={name as string} className="flex min-w-[640px] items-center gap-2">
                <span className="w-20 shrink-0 text-fg-muted">{name as string}</span>
                <div className="flex flex-1 gap-0.5">
                  {p.scenes.map((s) => (
                    <div key={s.id} title={`#${s.index + 1} · ${s.duration_seconds}s`} style={{ flexGrow: s.duration_seconds ?? 1, flexBasis: 0 }}
                      className={`truncate rounded px-1 py-1 ${color as string}`}>{(fn as (s: ProductionScene) => string)(s)}</div>
                  ))}
                </div>
              </div>
            ))}
            <div className="flex min-w-[640px] items-center gap-2">
              <span className="w-20 shrink-0 text-fg-muted">Trilha</span>
              <div className={`flex-1 rounded px-1 py-1 ${p.music ? "bg-magenta/25" : "border border-dashed border-line text-fg-muted"}`}>{p.music ? `${p.music.filename ?? "trilha"} · ${p.music.volume}%` : "sem trilha"}</div>
            </div>
            <p className="text-fg-muted">Duração total: {Math.round(total)} s. Edite cortes, durações, transições e legendas na aba Cenas.</p>
          </div>
        </Section>
      )}
    </div>
  );
}

// ---------- Thumbnail ----------
type Design = { text: string; font_size: number; text_color: string; outline_color: string; outline: number; shadow: boolean; position: string;
  uppercase: boolean; show_logo: boolean; zoom: number; focus_x: number; focus_y: number };
const POS: [string, string][] = [["superior_esquerdo", "Superior esquerdo"], ["superior_direito", "Superior direito"], ["centro", "Centro"],
  ["inferior_esquerdo", "Inferior esquerdo"], ["inferior_direito", "Inferior direito"]];

function ThumbEditor({ p, t }: { p: Production; t: ProductionThumb }) {
  const { run, pending } = useAct(p.id);
  const [d, setD] = React.useState<Design>(t.design as Design);
  if (!d) return null;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div className="space-y-1 sm:col-span-2"><Label>Texto</Label><Input value={d.text} maxLength={80} onChange={(e) => setD({ ...d, text: e.target.value })} /></div>
      <div className="space-y-1"><Label>Tamanho da fonte: {d.font_size}</Label><input type="range" min={30} max={220} value={d.font_size} onChange={(e) => setD({ ...d, font_size: Number(e.target.value) })} className="w-full accent-[var(--color-brand)]" /></div>
      <div className="space-y-1"><Label>Posição</Label><NativeSelect value={d.position} onChange={(e) => setD({ ...d, position: e.target.value })}>{POS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</NativeSelect></div>
      <div className="flex items-end gap-3">
        <div className="space-y-1"><Label>Cor</Label><input type="color" value={d.text_color} onChange={(e) => setD({ ...d, text_color: e.target.value.toUpperCase() })} className="h-9 w-12 rounded border border-line bg-transparent" /></div>
        <div className="space-y-1"><Label>Contorno</Label><input type="color" value={d.outline_color} onChange={(e) => setD({ ...d, outline_color: e.target.value.toUpperCase() })} className="h-9 w-12 rounded border border-line bg-transparent" /></div>
        <div className="flex-1 space-y-1"><Label>Espessura: {d.outline}</Label><input type="range" min={0} max={20} value={d.outline} onChange={(e) => setD({ ...d, outline: Number(e.target.value) })} className="w-full accent-[var(--color-brand)]" /></div>
      </div>
      <div className="space-y-1"><Label>Zoom (recorte): {d.zoom.toFixed(2)}x</Label><input type="range" min={1} max={2} step={0.05} value={d.zoom} onChange={(e) => setD({ ...d, zoom: Number(e.target.value) })} className="w-full accent-[var(--color-brand)]" /></div>
      <div className="space-y-1"><Label>Foco horizontal</Label><input type="range" min={0} max={1} step={0.05} value={d.focus_x} onChange={(e) => setD({ ...d, focus_x: Number(e.target.value) })} className="w-full accent-[var(--color-brand)]" /></div>
      <div className="space-y-1"><Label>Foco vertical</Label><input type="range" min={0} max={1} step={0.05} value={d.focus_y} onChange={(e) => setD({ ...d, focus_y: Number(e.target.value) })} className="w-full accent-[var(--color-brand)]" /></div>
      <div className="flex flex-wrap gap-4 sm:col-span-2">
        <SwitchField checked={d.shadow} onCheckedChange={(v) => setD({ ...d, shadow: v })} label="Sombra" />
        <SwitchField checked={d.uppercase} onCheckedChange={(v) => setD({ ...d, uppercase: v })} label="Caixa alta" />
        <SwitchField checked={d.show_logo} onCheckedChange={(v) => setD({ ...d, show_logo: v })} label="Logo do molde" />
      </div>
      <div className="sm:col-span-2"><Button size="sm" disabled={pending || !!p.running_job} onClick={() => run(`/thumbnails/${t.id}`, { method: "PATCH", body: d, ok: "Thumbnail atualizada." })}><Save className="size-3.5" />Aplicar edição</Button></div>
    </div>
  );
}

function ThumbTab({ p }: { p: Production }) {
  const { run, pending } = useAct(p.id);
  const upload = useProductionUpload(p.id);
  const fileRef = React.useRef<HTMLInputElement>(null);
  const [count, setCount] = React.useState(3);
  const [prompt, setPrompt] = React.useState("");
  const [editing, setEditing] = React.useState<string | null>(null);
  const busy = !!p.running_job || pending;
  const current = p.thumbnails.find((t) => t.id === editing) ?? p.thumbnails.find((t) => t.selected) ?? p.thumbnails[0];
  const withImage = p.scenes.filter((s) => s.image_url);
  return (
    <div className="space-y-5">
      <Section title="Criar thumbnails" actions={<span className="text-xs text-fg-muted">1280×720 (16:9), JPG até 2 MB</span>}>
        <div className="grid gap-4 md:grid-cols-3">
          <div className="space-y-2">
            <Label>Gerar com IA</Label>
            <div className="flex gap-2">
              <NativeSelect value={count} onChange={(e) => setCount(Number(e.target.value))}>{[1, 2, 3, 4].map((n) => <option key={n} value={n}>{n} {n === 1 ? "variação" : "variações"}</option>)}</NativeSelect>
            </div>
            <Input value={prompt} maxLength={500} placeholder="Ideia visual (opcional)" onChange={(e) => setPrompt(e.target.value)} />
            <CostedJobButton productionId={p.id} step="thumbnail" count={count} path="/thumbnails/generate" body={{ count, prompt }} size="sm"
              label="Gerar variações" icon={<Sparkles className="size-3.5" />} disabled={busy} />
          </div>
          <div className="space-y-2">
            <Label>A partir de uma cena</Label>
            {withImage.length ? (
              <div className="flex flex-wrap gap-1.5">
                {withImage.slice(0, 8).map((s) => (
                  <button key={s.id} type="button" disabled={busy} onClick={() => run(`/thumbnails/from-scene/${s.id}`, { ok: "Thumbnail criada a partir da cena." })}
                    className="h-12 w-20 overflow-hidden rounded border border-line hover:border-brand" title={`Cena ${s.index + 1}`}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={s.image_url!} alt="" className="h-full w-full object-cover" />
                  </button>
                ))}
              </div>
            ) : <p className="text-xs text-fg-muted">Produza as cenas para usar um quadro do vídeo.</p>}
          </div>
          <div className="space-y-2">
            <Label>Imagem própria</Label>
            <input ref={fileRef} type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) upload.mutate({ path: "/thumbnails/upload", file: f }, { onSuccess: () => toast.success("Imagem enviada."), onError: (er) => toast.error(errorMessage(er)) });
              e.target.value = "";
            }} />
            <Button size="sm" variant="outline" disabled={busy || upload.isPending} onClick={() => fileRef.current?.click()}><Upload className="size-3.5" />Enviar imagem</Button>
          </div>
        </div>
      </Section>
      {p.thumbnails.length > 0 && (
        <div className="grid gap-5 lg:grid-cols-[1fr_380px]">
          <Section title="Variações">
            <div className="grid gap-3 sm:grid-cols-2">
              {p.thumbnails.map((t) => (
                <div key={t.id} className={`overflow-hidden rounded-xl border ${t.selected ? "border-brand" : "border-line"}`}>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  {t.url && <img src={t.url} alt="Thumbnail" className="aspect-video w-full object-cover" />}
                  <div className="flex items-center justify-between gap-2 p-2">
                    <span className="text-xs text-fg-muted">{t.source === "ai" ? "IA" : t.source === "frame" ? "Cena" : "Enviada"}{t.is_mock ? " · demonstração" : ""}</span>
                    <div className="flex gap-1.5">
                      <Button size="sm" variant="ghost" onClick={() => setEditing(t.id)}>Editar</Button>
                      {t.selected ? <Badge variant="success">Favorita</Badge> : <Button size="sm" variant="outline" disabled={busy} onClick={() => run(`/thumbnails/${t.id}/select`, { ok: "Thumbnail favorita definida." })}>Escolher</Button>}
                    </div>
                  </div>
                </div>
              ))}
            </div>
            <p className="mt-3 text-xs text-fg-muted">Compare as opções e escolha a favorita. Uma thumbnail não garante cliques ou visualizações.</p>
          </Section>
          {current && (
            <Section title="Editor">
              {current.url && (
                <div className="mb-4 flex items-end gap-3">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={current.url} alt="Tamanho real" className="w-full max-w-[240px] rounded border border-line" />
                  <div><p className="mb-1 text-[10px] text-fg-muted">Tamanho reduzido</p>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={current.url} alt="Tamanho reduzido" className="h-[47px] w-[84px] rounded border border-line object-cover" /></div>
                </div>
              )}
              <ThumbEditor key={`${current.id}:${JSON.stringify(current.design)}`} p={p} t={current} />
            </Section>
          )}
        </div>
      )}
    </div>
  );
}

// ---------- Metadados ----------
function MetaTab({ p }: { p: Production }) {
  const { run, pending } = useAct(p.id);
  const m = p.metadata;
  const [title, setTitle] = React.useState(m?.selected_title ?? "");
  const [desc, setDesc] = React.useState(m?.description ?? "");
  const [tags, setTags] = React.useState((m?.tags ?? []).join(", "));
  const [hashtags, setHashtags] = React.useState((m?.hashtags ?? []).join(" "));
  const [links, setLinks] = React.useState((m?.links ?? []).join("\n"));
  const busy = !!p.running_job || pending;
  const gen = (
    <CostedJobButton productionId={p.id} step="metadata" path="/metadata" label={m ? "Gerar novamente" : "Gerar títulos, descrição e tags"}
      icon={<Sparkles className="size-4" />} variant={m ? "outline" : "default"} size={m ? "sm" : "default"} disabled={busy || !p.scenes.length} />
  );
  if (!m) return <Section title="Títulos, descrição e SEO"><p className="mb-4 text-sm text-fg-muted">{p.scenes.length ? "Gere alternativas de título, descrição com capítulos, hashtags e tags a partir do roteiro." : "Gere o roteiro primeiro."}</p>{gen}</Section>;
  const save = (extra: Record<string, unknown> = {}) => run("/metadata", {
    method: "PATCH", ok: "Metadados salvos.",
    body: { selected_title: title, description: desc, tags: tags.split(",").map((t) => t.trim()).filter(Boolean),
      hashtags: hashtags.split(/\s+/).filter(Boolean), links: links.split("\n").map((l) => l.trim()).filter(Boolean), ...extra },
  });
  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_340px]">
      <Section title="Títulos, descrição e tags" actions={gen}>
        <div className="space-y-4">
          <div className="space-y-2">
            <Label>Título</Label>
            <div className="space-y-1.5">
              {m.titles.map((t) => (
                <label key={t} className="flex cursor-pointer items-start gap-2 text-sm">
                  <input type="radio" name="title" checked={title === t} onChange={() => setTitle(t)} className="mt-1 accent-[var(--color-brand)]" />{t}
                </label>
              ))}
            </div>
            <Input value={title} maxLength={100} onChange={(e) => setTitle(e.target.value)} />
            <p className="text-right text-xs text-fg-muted">{title.length}/100</p>
          </div>
          <div className="space-y-1.5"><Label>Descrição</Label><Textarea rows={12} maxLength={5000} value={desc} onChange={(e) => setDesc(e.target.value)} />
            <p className="text-right text-xs text-fg-muted">{desc.length}/5000</p></div>
          <div className="space-y-1.5"><Label>Links (um por linha)</Label><Textarea rows={2} value={links} onChange={(e) => setLinks(e.target.value)} placeholder="https://..." /></div>
          <div className="space-y-1.5"><Label>Hashtags</Label><Input value={hashtags} onChange={(e) => setHashtags(e.target.value)} /></div>
          <div className="space-y-1.5"><Label>Tags (separadas por vírgula)</Label><Textarea rows={2} value={tags} onChange={(e) => setTags(e.target.value)} /></div>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={busy} onClick={() => save()}><Save className="size-3.5" />Salvar</Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => run("/metadata", {
              method: "PATCH", ok: "Descrição remontada com capítulos, links e hashtags.",
              body: { selected_title: title, links: links.split("\n").map((l) => l.trim()).filter(Boolean), hashtags: hashtags.split(/\s+/).filter(Boolean), rebuild_description: true },
            })}><RefreshCw className="size-3.5" />Remontar descrição</Button>
          </div>
          {m.is_mock && <p className="text-xs text-amber-400">Conteúdo de demonstração (IA não configurada).</p>}
        </div>
      </Section>
      <div className="space-y-5">
        {p.seo && (
          <Section title="Indicador de SEO">
            <p className="text-[34px] font-semibold leading-none tracking-tight">{p.seo.score}<span className="text-base font-normal text-fg-muted">/100</span></p>
            <ul className="mt-3 space-y-1.5 text-xs">
              {p.seo.factors.map((f) => (
                <li key={f.key}>
                  <div className="flex justify-between"><span className="text-fg-muted">{f.label}</span><span>{f.points}/{f.max}</span></div>
                  <div className="mt-0.5 h-1.5 rounded-full bg-bg"><div className="h-1.5 rounded-full bg-brand" style={{ width: `${(f.points / f.max) * 100}%` }} /></div>
                </li>
              ))}
            </ul>
            {p.seo.recommendations.length > 0 && (
              <div className="mt-4"><p className="mb-1 text-xs font-semibold">Recomendações</p>
                <ul className="list-disc space-y-0.5 pl-4 text-xs text-fg-muted">{p.seo.recommendations.map((r) => <li key={r}>{r}</li>)}</ul></div>
            )}
            <p className="mt-3 text-[11px] text-fg-muted">{p.seo.disclaimer}</p>
          </Section>
        )}
        {p.chapters.length > 0 && (
          <Section title="Capítulos">
            <ul className="space-y-1 text-xs">{p.chapters.map((c) => <li key={c.time}><span className="font-mono text-brand-light">{c.time}</span> {c.title}</li>)}</ul>
          </Section>
        )}
      </div>
    </div>
  );
}

function Workspace() {
  const params = useParams<{ id: string }>();
  const qs = useSearchParams();
  const id = params?.id;
  const { data: p, error, isLoading } = useProduction(id);
  if (error) return <ErrorAlert error={error} />;
  if (isLoading || !p) return <Skeleton className="h-96 rounded-2xl" />;
  const autoPending = p.mode === "automatic" && !p.script;
  return (
    <div className="space-y-5">
      <Link href="/app/youtube/produzir" className="inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-fg"><ArrowLeft className="size-4" />Produções</Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="page-title">{p.title}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <ProjectStatusBadge status={p.status} />
            <Badge variant="secondary">{MODE_LABEL[p.mode]}</Badge>
            <Badge variant="secondary">{p.aspect}</Badge>
            {p.brief.editing_style_label && <Badge variant="default">{p.brief.editing_style_label}</Badge>}
          </div>
        </div>
        {autoPending && (
          <CostedJobButton productionId={p.id} step="auto" path="/auto" label="Produzir automaticamente" icon={<Wand2 className="size-4" />}
            disabled={!!p.running_job} autoOpen={qs?.get("iniciar") === "1"}
            description="A CLIPIA cria o roteiro, divide em cenas, gera narração e imagens, monta o vídeo com o estilo, cria a thumbnail e prepara os metadados. Você revisa tudo no final." />
        )}
      </div>
      {p.running_job && (
        <div className="rounded-xl border border-brand/30 bg-card-2 p-3 text-sm">
          <div className="flex justify-between"><span>Processando: {p.running_job.stage}</span><span>{p.running_job.progress}%</span></div>
          <div className="mt-2 h-1.5 rounded-full bg-bg"><div className="h-1.5 rounded-full bg-brand transition-all" style={{ width: `${p.running_job.progress}%` }} /></div>
        </div>
      )}
      {p.last_failure && <FailurePanel p={p} />}
      <Tabs defaultValue="roteiro">
        <TabsList className="h-auto flex-wrap justify-start">
          <TabsTrigger value="roteiro">Roteiro</TabsTrigger>
          <TabsTrigger value="cenas">Cenas{p.scenes.length ? ` (${p.scenes.length})` : ""}</TabsTrigger>
          <TabsTrigger value="audio">Narração e áudio</TabsTrigger>
          <TabsTrigger value="video">Vídeo</TabsTrigger>
          <TabsTrigger value="thumb">Thumbnail</TabsTrigger>
          <TabsTrigger value="meta">Metadados</TabsTrigger>
        </TabsList>
        <TabsContent value="roteiro" className="mt-5"><ScriptTab key={JSON.stringify(p.script ?? null)} p={p} /></TabsContent>
        <TabsContent value="cenas" className="mt-5"><ScenesTab p={p} /></TabsContent>
        <TabsContent value="audio" className="mt-5"><AudioTab p={p} /></TabsContent>
        <TabsContent value="video" className="mt-5"><VideoTab p={p} /></TabsContent>
        <TabsContent value="thumb" className="mt-5"><ThumbTab p={p} /></TabsContent>
        <TabsContent value="meta" className="mt-5"><MetaTab key={JSON.stringify(p.metadata ?? null)} p={p} /></TabsContent>
      </Tabs>
    </div>
  );
}

export default function ProductionPage() {
  return (
    <React.Suspense fallback={<Skeleton className="h-96 rounded-2xl" />}>
      <Workspace />
    </React.Suspense>
  );
}
