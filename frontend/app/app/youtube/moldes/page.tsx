"use client";
import * as React from "react";
import { ArrowLeft, Copy, ImagePlus, Layers, Pencil, Plus, Star, Trash2, X } from "lucide-react";
import { ErrorAlert, errorMessage } from "@/components/api-error";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { VoiceSelect } from "@/components/youtube/voice-select";
import { NativeSelect } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { SwitchField } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import {
  useSaveTemplate,
  useStyles,
  useTemplateAction,
  useTemplates,
  useTemplatesCatalog,
  useYoutubeChannels,
} from "@/hooks/use-youtube";
import { uploadWithProgress } from "@/lib/api";
import type { ScriptStep, TemplatesCatalog, YoutubeTemplate } from "@/lib/types";

type Opt = [string, string][];
const O = {
  tone: [["informativo", "Informativo"], ["descontraido", "Descontraído"], ["dramatico", "Dramático"], ["misterioso", "Misterioso"], ["inspirador", "Inspirador"], ["humoristico", "Humorístico"], ["serio", "Sério"], ["didatico", "Didático"]] as Opt,
  narrative_style: [["documentario", "Documentário"], ["storytelling", "Storytelling"], ["lista", "Lista / Top N"], ["tutorial", "Tutorial"], ["analise", "Análise"], ["entrevista", "Entrevista"], ["noticia", "Notícia"]] as Opt,
  format: [["horizontal", "Horizontal (16:9)"], ["vertical", "Vertical (9:16)"]] as Opt,
  narration_type: [["ia", "Voz de IA"], ["propria", "Narração própria"], ["sem_narracao", "Sem narração"]] as Opt,
  visual_style: [["realista", "Realista"], ["cinematografico", "Cinematográfico"], ["ilustrado", "Ilustrado"], ["anime", "Anime"], ["3d", "3D"], ["minimalista", "Minimalista"], ["colagem", "Colagem"], ["pixel_art", "Pixel art"]] as Opt,
  thumbnail_style: [["rosto_expressivo", "Rosto expressivo"], ["texto_grande", "Texto grande"], ["minimalista", "Minimalista"], ["comparativo", "Comparativo"], ["misterio", "Mistério"], ["colagem", "Colagem"]] as Opt,
  transitions: [["corte_seco", "Corte seco"], ["fade", "Fade"], ["zoom", "Zoom"], ["deslize", "Deslize"], ["glitch", "Glitch"], ["whip_pan", "Whip pan"], ["dinamicas", "Dinâmicas (variadas)"]] as Opt,
  caption_style: [["classica", "Clássica"], ["destaque_palavra", "Destaque por palavra"], ["karaoke", "Karaokê"], ["caixa", "Caixa"], ["minimalista", "Minimalista"]] as Opt,
  caption_position: [["inferior", "Inferior"], ["centro", "Centro"], ["superior", "Superior"]] as Opt,
  caption_size: [["pequena", "Pequena"], ["media", "Média"], ["grande", "Grande"]] as Opt,
  mood: [["epica", "Épica"], ["misteriosa", "Misteriosa"], ["calma", "Calma"], ["energetica", "Energética"], ["tensa", "Tensa"], ["inspiradora", "Inspiradora"], ["divertida", "Divertida"], ["corporativa", "Corporativa"]] as Opt,
  wm_position: [["superior_esquerdo", "Superior esquerdo"], ["superior_direito", "Superior direito"], ["inferior_esquerdo", "Inferior esquerdo"], ["inferior_direito", "Inferior direito"]] as Opt,
};

type Settings = {
  niche: string; subniche: string; audience: string; language: string; country: string; tone: string; narrative_style: string;
  duration_seconds: number; format: string; narration_type: string; voice: string; speech_rate: number; visual_style: string;
  editing_style: string | null; thumbnail_style: string; palette: string[]; typography: { heading: string; body: string };
  captions: { enabled: boolean; style: string; position: string; size: string; color: string; highlight_color: string; uppercase: boolean };
  music: { enabled: boolean; mood: string; volume: number }; transitions: string; cta: string; notes: string;
};
type Identity = {
  logo_asset_id: string | null; watermark_asset_id: string | null; watermark_position: string; watermark_opacity: number;
  colors: string[]; fonts: string[]; graphic_elements: string; logo_url?: string | null; watermark_url?: string | null;
};
type Draft = { id?: string; name: string; settings: Settings; script_structure: ScriptStep[]; identity: Identity; channel_ids: string[] };

const HEX = /^#[0-9A-Fa-f]{6}$/;

function fromTemplate(t: YoutubeTemplate | null, cat: TemplatesCatalog): Draft {
  if (!t) {
    return {
      name: "", channel_ids: [],
      settings: structuredClone(cat.defaults.settings) as unknown as Settings,
      script_structure: structuredClone(cat.defaults.script_structure),
      identity: structuredClone(cat.defaults.identity) as unknown as Identity,
    };
  }
  return {
    id: t.id, name: t.name, channel_ids: [...t.channel_ids],
    settings: { ...(cat.defaults.settings as unknown as Settings), ...(structuredClone(t.settings) as unknown as Settings) },
    script_structure: structuredClone(t.script_structure),
    identity: { ...(cat.defaults.identity as unknown as Identity), ...(structuredClone(t.identity) as unknown as Identity) },
  };
}

function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <div className="space-y-1.5">
      <Label>{label}</Label>
      {children}
      {hint && <p className="text-xs text-fg-muted">{hint}</p>}
    </div>
  );
}

function Sel({ value, onChange, options }: { value: string; onChange: (v: string) => void; options: Opt }) {
  return (
    <NativeSelect value={value} onChange={(e) => onChange(e.target.value)}>
      {options.map(([k, l]) => (
        <option key={k} value={k}>{l}</option>
      ))}
    </NativeSelect>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-card p-5">
      <h2 className="mb-4 text-sm font-semibold uppercase tracking-wide text-brand-light">{title}</h2>
      <div className="grid gap-4 sm:grid-cols-2">{children}</div>
    </section>
  );
}

function ColorList({ colors, onChange, max = 8 }: { colors: string[]; onChange: (c: string[]) => void; max?: number }) {
  const [hex, setHex] = React.useState("#963FFF");
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        {colors.map((c, i) => (
          <span key={`${c}-${i}`} className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2 py-1 text-xs">
            <span className="h-4 w-4 rounded" style={{ background: c }} />
            {c}
            <button type="button" aria-label={`Remover ${c}`} onClick={() => onChange(colors.filter((_, j) => j !== i))}>
              <X className="h-3 w-3" />
            </button>
          </span>
        ))}
      </div>
      {colors.length < max && (
        <div className="flex items-center gap-2">
          <input type="color" value={HEX.test(hex) ? hex : "#000000"} onChange={(e) => setHex(e.target.value.toUpperCase())} className="h-9 w-10 rounded border border-line bg-transparent" aria-label="Escolher cor" />
          <Input value={hex} onChange={(e) => setHex(e.target.value)} className="w-28" maxLength={7} />
          <Button type="button" variant="outline" size="sm" disabled={!HEX.test(hex)} onClick={() => onChange([...colors, hex.toUpperCase()])}>
            Adicionar
          </Button>
        </div>
      )}
    </div>
  );
}

function BrandUpload({ slot, url, onUploaded, onClear }: { slot: "logo" | "watermark"; url?: string | null; onUploaded: (id: string, url: string) => void; onClear: () => void }) {
  const ref = React.useRef<HTMLInputElement>(null);
  const [pct, setPct] = React.useState<number | null>(null);
  async function pick(f: File | undefined) {
    if (!f) return;
    if (f.size > 5 * 1024 * 1024) return toast.error("Imagens até 5 MB.");
    setPct(0);
    try {
      const r = await uploadWithProgress<{ asset_id: string; url: string }>(`/youtube/templates/assets?slot=${slot}`, f, setPct).promise;
      onUploaded(r.asset_id, r.url);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setPct(null);
      if (ref.current) ref.current.value = "";
    }
  }
  return (
    <div className="flex items-center gap-3">
      <div className="flex h-16 w-16 items-center justify-center overflow-hidden rounded-xl border border-dashed border-line bg-bg">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {url ? <img src={url} alt={slot === "logo" ? "Logo" : "Marca d'água"} className="h-full w-full object-contain" /> : <ImagePlus className="h-5 w-5 text-fg-muted" />}
      </div>
      <input ref={ref} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(e) => pick(e.target.files?.[0])} />
      <div className="flex flex-col gap-1">
        <Button type="button" variant="outline" size="sm" disabled={pct !== null} onClick={() => ref.current?.click()}>
          {pct !== null ? `Enviando ${pct}%` : url ? "Trocar imagem" : "Enviar imagem"}
        </Button>
        {url && (
          <button type="button" className="text-xs text-fg-muted hover:text-fg" onClick={onClear}>Remover</button>
        )}
      </div>
    </div>
  );
}

function Preview({ d, cat }: { d: Draft; cat: TemplatesCatalog }) {
  const s = d.settings;
  const style = cat.editing_styles.find((e) => e.key === s.editing_style)?.label;
  const steps = d.script_structure.filter((x) => x.enabled);
  const label = (o: Opt, k: string) => o.find(([v]) => v === k)?.[1] ?? k;
  const vertical = s.format === "vertical";
  return (
    <div className="space-y-4 rounded-2xl border border-line bg-card p-5 lg:sticky lg:top-6">
      <h2 className="text-sm font-semibold uppercase tracking-wide text-brand-light">Prévia</h2>
      <div className={`relative mx-auto overflow-hidden rounded-xl border border-line ${vertical ? "aspect-[9/16] w-40" : "aspect-video w-full"}`}
        style={{ background: `linear-gradient(135deg, ${s.palette[0] ?? "#070609"}, ${s.palette[1] ?? "#25113D"})` }}>
        <p className="absolute left-3 top-3 text-sm font-bold" style={{ fontFamily: s.typography.heading, color: s.palette[3] ?? "#fff" }}>
          {d.name || "Seu molde"}
        </p>
        {d.identity.watermark_url && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={d.identity.watermark_url} alt="" className={`absolute h-8 w-8 object-contain ${d.identity.watermark_position.startsWith("superior") ? "top-2" : "bottom-2"} ${d.identity.watermark_position.endsWith("esquerdo") ? "left-2" : "right-2"}`}
            style={{ opacity: d.identity.watermark_opacity / 100 }} />
        )}
        {s.captions.enabled && (
          <p className={`absolute inset-x-3 text-center font-semibold ${s.captions.position === "superior" ? "top-10" : s.captions.position === "centro" ? "top-1/2 -translate-y-1/2" : "bottom-3"} ${s.captions.size === "grande" ? "text-base" : s.captions.size === "pequena" ? "text-[10px]" : "text-xs"} ${s.captions.style === "caixa" ? "rounded bg-black/70 px-1 py-0.5" : ""}`}
            style={{ color: s.captions.color, fontFamily: s.typography.body, textTransform: s.captions.uppercase ? "uppercase" : undefined }}>
            Assim ficam as <span style={{ color: s.captions.highlight_color }}>legendas</span> do vídeo
          </p>
        )}
      </div>
      <div className="flex flex-wrap gap-1.5">
        {s.palette.map((c, i) => <span key={i} title={c} className="h-6 w-6 rounded-md border border-line" style={{ background: c }} />)}
      </div>
      <dl className="grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
        <dt className="text-fg-muted">Tom</dt><dd>{label(O.tone, s.tone)}</dd>
        <dt className="text-fg-muted">Narrativa</dt><dd>{label(O.narrative_style, s.narrative_style)}</dd>
        <dt className="text-fg-muted">Duração</dt><dd>{Math.floor(s.duration_seconds / 60)}min {s.duration_seconds % 60 ? `${s.duration_seconds % 60}s` : ""}</dd>
        <dt className="text-fg-muted">Estilo visual</dt><dd>{label(O.visual_style, s.visual_style)}</dd>
        <dt className="text-fg-muted">Edição</dt><dd>{style ?? "—"}</dd>
        <dt className="text-fg-muted">Thumbnail</dt><dd>{label(O.thumbnail_style, s.thumbnail_style)}</dd>
        <dt className="text-fg-muted">Tipografia</dt><dd>{s.typography.heading} / {s.typography.body}</dd>
        <dt className="text-fg-muted">Trilha</dt><dd>{s.music.enabled ? `${label(O.mood, s.music.mood)} · ${s.music.volume}%` : "Sem trilha"}</dd>
      </dl>
      <div>
        <p className="mb-1.5 text-xs text-fg-muted">Estrutura do roteiro</p>
        <ol className="space-y-1 text-xs">
          {steps.map((x, i) => (
            <li key={x.key} className="flex gap-2"><span className="text-brand-light">{i + 1}.</span>{cat.script_steps.find((c) => c.key === x.key)?.label}</li>
          ))}
          {!steps.length && <li className="text-fg-muted">Nenhuma etapa ativa.</li>}
        </ol>
      </div>
    </div>
  );
}

function Editor({ initial, cat, onClose }: { initial: Draft; cat: TemplatesCatalog; onClose: () => void }) {
  const [d, setD] = React.useState<Draft>(initial);
  const channels = useYoutubeChannels();
  const customStyles = (useStyles().data?.custom ?? []).filter((x) => x.status === "ready");
  const save = useSaveTemplate();
  const s = d.settings;
  const set = (patch: Partial<Settings>) => setD((p) => ({ ...p, settings: { ...p.settings, ...patch } }));
  const setId = (patch: Partial<Identity>) => setD((p) => ({ ...p, identity: { ...p.identity, ...patch } }));
  const setStep = (key: string, patch: Partial<ScriptStep>) =>
    setD((p) => ({ ...p, script_structure: p.script_structure.map((x) => (x.key === key ? { ...x, ...patch } : x)) }));
  const activeChannels = (channels.data?.items ?? []).filter((c) => c.status !== "disconnected");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!d.name.trim()) return toast.error("Dê um nome ao molde.");
    // eslint-disable-next-line @typescript-eslint/no-unused-vars
    const { logo_url, watermark_url, ...identity } = d.identity;
    try {
      await save.mutateAsync({
        id: d.id,
        body: { name: d.name.trim(), settings: { ...s, editing_style: s.editing_style || null }, script_structure: d.script_structure, identity, channel_ids: d.channel_ids },
      });
      toast.success(d.id ? "Molde atualizado." : "Molde criado.");
      onClose();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button type="button" onClick={onClose} className="inline-flex items-center gap-1.5 text-sm text-fg-muted hover:text-fg">
          <ArrowLeft className="h-4 w-4" /> Voltar aos moldes
        </button>
        <div className="flex gap-2">
          <Button type="button" variant="outline" onClick={onClose}>Cancelar</Button>
          <Button type="submit" disabled={save.isPending}>{save.isPending ? "Salvando…" : "Salvar molde"}</Button>
        </div>
      </div>
      <div className="grid gap-5 lg:grid-cols-[1fr_320px]">
        <div className="space-y-5">
          <Section title="Geral">
            <Field label="Nome do molde"><Input value={d.name} maxLength={120} onChange={(e) => setD({ ...d, name: e.target.value })} placeholder="Ex.: Mistérios do espaço" /></Field>
            <Field label="Nicho"><Input value={s.niche} maxLength={80} onChange={(e) => set({ niche: e.target.value })} /></Field>
            <Field label="Subnicho"><Input value={s.subniche} maxLength={80} onChange={(e) => set({ subniche: e.target.value })} /></Field>
            <Field label="Idioma" hint="Ex.: pt-BR, en-US, es"><Input value={s.language} maxLength={5} onChange={(e) => set({ language: e.target.value })} /></Field>
            <Field label="País" hint="Código de 2 letras (BR, US…)"><Input value={s.country} maxLength={2} onChange={(e) => set({ country: e.target.value.toUpperCase() })} /></Field>
            <Field label="Formato"><Sel value={s.format} onChange={(v) => set({ format: v })} options={O.format} /></Field>
            <div className="sm:col-span-2"><Field label="Público-alvo"><Textarea rows={2} maxLength={300} value={s.audience} onChange={(e) => set({ audience: e.target.value })} /></Field></div>
            <div className="sm:col-span-2">
              <Field label="Canais associados" hint={activeChannels.length ? "Um molde pode ser usado em vários canais." : "Conecte um canal em Meus Canais para associar."}>
                <div className="flex flex-wrap gap-2">
                  {activeChannels.map((c) => {
                    const on = d.channel_ids.includes(c.id);
                    return (
                      <button key={c.id} type="button" aria-pressed={on}
                        onClick={() => setD({ ...d, channel_ids: on ? d.channel_ids.filter((x) => x !== c.id) : [...d.channel_ids, c.id] })}
                        className={`rounded-full border px-3 py-1 text-xs transition ${on ? "border-brand bg-brand/20 text-fg" : "border-line text-fg-muted hover:text-fg"}`}>
                        {c.title}
                      </button>
                    );
                  })}
                </div>
              </Field>
            </div>
          </Section>

          <Section title="Comunicação e narração">
            <Field label="Tom de comunicação"><Sel value={s.tone} onChange={(v) => set({ tone: v })} options={O.tone} /></Field>
            <Field label="Estilo narrativo"><Sel value={s.narrative_style} onChange={(v) => set({ narrative_style: v })} options={O.narrative_style} /></Field>
            <Field label="Duração desejada (segundos)"><Input type="number" min={15} max={3600} value={s.duration_seconds} onChange={(e) => set({ duration_seconds: Number(e.target.value) })} /></Field>
            <Field label="Tipo de narração"><Sel value={s.narration_type} onChange={(v) => set({ narration_type: v })} options={O.narration_type} /></Field>
            <Field label="Voz" hint="Nome ou descrição da voz preferida"><VoiceSelect value={s.voice} language={s.language} onChange={(v) => set({ voice: v })} emptyLabel="Padrão do idioma" disabled={s.narration_type !== "ia"} /></Field>
            <Field label={`Velocidade da fala: ${s.speech_rate.toFixed(2)}x`}><input type="range" min={0.5} max={2} step={0.05} value={s.speech_rate} onChange={(e) => set({ speech_rate: Number(e.target.value) })} className="w-full accent-[var(--color-brand)]" /></Field>
            <div className="sm:col-span-2"><Field label="CTA padrão"><Input value={s.cta} maxLength={300} onChange={(e) => set({ cta: e.target.value })} placeholder="Ex.: Inscreva-se e ative o sininho" /></Field></div>
          </Section>

          <Section title="Visual e edição">
            <Field label="Estilo visual"><Sel value={s.visual_style} onChange={(v) => set({ visual_style: v })} options={O.visual_style} /></Field>
            <Field label="Estilo de edição"><Sel value={s.editing_style ?? ""} onChange={(v) => set({ editing_style: v || null })} options={[["", "Nenhum"], ...cat.editing_styles.map((e) => [e.key, e.label] as [string, string]), ...customStyles.map((x) => [x.key, `${x.label} (personalizado)`] as [string, string])]} /></Field>
            <Field label="Estilo de thumbnail"><Sel value={s.thumbnail_style} onChange={(v) => set({ thumbnail_style: v })} options={O.thumbnail_style} /></Field>
            <Field label="Transições"><Sel value={s.transitions} onChange={(v) => set({ transitions: v })} options={O.transitions} /></Field>
            <Field label="Fonte dos títulos"><Input value={s.typography.heading} maxLength={60} onChange={(e) => set({ typography: { ...s.typography, heading: e.target.value } })} /></Field>
            <Field label="Fonte do corpo"><Input value={s.typography.body} maxLength={60} onChange={(e) => set({ typography: { ...s.typography, body: e.target.value } })} /></Field>
            <div className="sm:col-span-2"><Field label="Paleta de cores"><ColorList colors={s.palette} onChange={(palette) => set({ palette })} /></Field></div>
          </Section>

          <Section title="Legendas e trilha sonora">
            <div className="sm:col-span-2"><SwitchField checked={s.captions.enabled} onCheckedChange={(v) => set({ captions: { ...s.captions, enabled: v } })} label="Legendas ativadas" /></div>
            <Field label="Estilo da legenda"><Sel value={s.captions.style} onChange={(v) => set({ captions: { ...s.captions, style: v } })} options={O.caption_style} /></Field>
            <Field label="Posição"><Sel value={s.captions.position} onChange={(v) => set({ captions: { ...s.captions, position: v } })} options={O.caption_position} /></Field>
            <Field label="Tamanho"><Sel value={s.captions.size} onChange={(v) => set({ captions: { ...s.captions, size: v } })} options={O.caption_size} /></Field>
            <div className="flex items-end gap-4">
              <Field label="Cor"><input type="color" value={s.captions.color} onChange={(e) => set({ captions: { ...s.captions, color: e.target.value.toUpperCase() } })} className="h-9 w-12 rounded border border-line bg-transparent" /></Field>
              <Field label="Destaque"><input type="color" value={s.captions.highlight_color} onChange={(e) => set({ captions: { ...s.captions, highlight_color: e.target.value.toUpperCase() } })} className="h-9 w-12 rounded border border-line bg-transparent" /></Field>
              <SwitchField checked={s.captions.uppercase} onCheckedChange={(v) => set({ captions: { ...s.captions, uppercase: v } })} label="Caixa alta" />
            </div>
            <div className="sm:col-span-2"><SwitchField checked={s.music.enabled} onCheckedChange={(v) => set({ music: { ...s.music, enabled: v } })} label="Trilha sonora" /></div>
            <Field label="Clima da trilha"><Sel value={s.music.mood} onChange={(v) => set({ music: { ...s.music, mood: v } })} options={O.mood} /></Field>
            <Field label={`Volume da trilha: ${s.music.volume}%`}><input type="range" min={0} max={100} value={s.music.volume} onChange={(e) => set({ music: { ...s.music, volume: Number(e.target.value) } })} className="w-full accent-[var(--color-brand)]" /></Field>
          </Section>

          <section className="rounded-2xl border border-line bg-card p-5">
            <h2 className="mb-1 text-sm font-semibold uppercase tracking-wide text-brand-light">Estrutura do roteiro</h2>
            <p className="mb-4 text-xs text-fg-muted">Ative as etapas e escreva instruções específicas para cada uma.</p>
            <div className="space-y-3">
              {d.script_structure.map((x) => (
                <div key={x.key} className={`rounded-xl border p-3 ${x.enabled ? "border-line" : "border-line/50 opacity-60"}`}>
                  <SwitchField checked={x.enabled} onCheckedChange={(v) => setStep(x.key, { enabled: v })} label={cat.script_steps.find((c) => c.key === x.key)?.label ?? x.key} />
                  {x.enabled && (
                    <Textarea className="mt-2" rows={2} maxLength={1000} value={x.instructions} placeholder="Instruções para esta etapa (opcional)" onChange={(e) => setStep(x.key, { instructions: e.target.value })} />
                  )}
                </div>
              ))}
            </div>
          </section>

          <Section title="Identidade visual">
            <Field label="Logo"><BrandUpload slot="logo" url={d.identity.logo_url} onUploaded={(id, url) => setId({ logo_asset_id: id, logo_url: url })} onClear={() => setId({ logo_asset_id: null, logo_url: null })} /></Field>
            <Field label="Marca d'água"><BrandUpload slot="watermark" url={d.identity.watermark_url} onUploaded={(id, url) => setId({ watermark_asset_id: id, watermark_url: url })} onClear={() => setId({ watermark_asset_id: null, watermark_url: null })} /></Field>
            <Field label="Posição da marca d'água"><Sel value={d.identity.watermark_position} onChange={(v) => setId({ watermark_position: v })} options={O.wm_position} /></Field>
            <Field label={`Opacidade: ${d.identity.watermark_opacity}%`}><input type="range" min={10} max={100} value={d.identity.watermark_opacity} onChange={(e) => setId({ watermark_opacity: Number(e.target.value) })} className="w-full accent-[var(--color-brand)]" /></Field>
            <div className="sm:col-span-2"><Field label="Cores da marca"><ColorList colors={d.identity.colors} onChange={(colors) => setId({ colors })} /></Field></div>
            <div className="sm:col-span-2"><Field label="Fontes da marca" hint="Separe por vírgula (até 4)"><Input value={d.identity.fonts.join(", ")} onChange={(e) => setId({ fonts: e.target.value.split(",").map((f) => f.trimStart()).slice(0, 4) })} /></Field></div>
            <div className="sm:col-span-2"><Field label="Elementos gráficos"><Textarea rows={2} maxLength={1000} value={d.identity.graphic_elements} onChange={(e) => setId({ graphic_elements: e.target.value })} placeholder="Ex.: setas neon, molduras arredondadas, ícones lineares" /></Field></div>
            <div className="sm:col-span-2"><Field label="Observações"><Textarea rows={3} maxLength={3000} value={s.notes} onChange={(e) => set({ notes: e.target.value })} /></Field></div>
          </Section>
        </div>
        <Preview d={d} cat={cat} />
      </div>
    </form>
  );
}

function TemplateCard({ t, cat, channelName, onEdit }: { t: YoutubeTemplate; cat: TemplatesCatalog; channelName: (id: string) => string; onEdit: () => void }) {
  const action = useTemplateAction();
  const [confirm, setConfirm] = React.useState(false);
  const s = t.settings as unknown as Settings;
  const style = cat.editing_styles.find((e) => e.key === s.editing_style)?.label;
  async function run(a: "duplicate" | "default" | "delete", channelId?: string) {
    try {
      await action.mutateAsync({ id: t.id, action: a, channelId });
      toast.success(a === "duplicate" ? "Molde duplicado." : a === "delete" ? "Molde excluído." : "Molde definido como padrão.");
      setConfirm(false);
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }
  return (
    <div className="flex flex-col rounded-2xl border border-line bg-card p-5">
      <div className="mb-3 flex items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold">{t.name}</h3>
          <p className="text-xs text-fg-muted">{[s.niche, s.subniche].filter(Boolean).join(" · ") || "Sem nicho definido"}</p>
        </div>
        {t.is_default && <Badge variant="success">Padrão</Badge>}
      </div>
      <div className="mb-3 flex gap-1">
        {(s.palette ?? []).map((c, i) => <span key={i} className="h-4 w-4 rounded" style={{ background: c }} />)}
      </div>
      <div className="mb-3 flex flex-wrap gap-1.5">
        <Badge variant="secondary">{s.format === "vertical" ? "Vertical" : "Horizontal"}</Badge>
        <Badge variant="secondary">{Math.round(s.duration_seconds / 60)} min</Badge>
        {style && <Badge variant="default">{style}</Badge>}
      </div>
      <p className="mb-4 text-xs text-fg-muted">
        {t.channel_ids.length ? `Canais: ${t.channel_ids.map(channelName).join(", ")}` : "Sem canal associado"}
        {t.default_for_channel_ids.length > 0 && ` · padrão em ${t.default_for_channel_ids.map(channelName).join(", ")}`}
      </p>
      <div className="mt-auto flex flex-wrap gap-2">
        <Button size="sm" variant="outline" onClick={onEdit}><Pencil className="mr-1.5 h-3.5 w-3.5" />Editar</Button>
        <Button size="sm" variant="outline" disabled={action.isPending} onClick={() => run("duplicate")}><Copy className="mr-1.5 h-3.5 w-3.5" />Duplicar</Button>
        {!t.is_default && (
          <Button size="sm" variant="outline" disabled={action.isPending} onClick={() => run("default")}><Star className="mr-1.5 h-3.5 w-3.5" />Padrão</Button>
        )}
        {t.channel_ids.filter((c) => !t.default_for_channel_ids.includes(c)).map((c) => (
          <Button key={c} size="sm" variant="ghost" disabled={action.isPending} onClick={() => run("default", c)}>Padrão em {channelName(c)}</Button>
        ))}
        <Button size="sm" variant="ghost" aria-label="Excluir molde" onClick={() => setConfirm(true)}><Trash2 className="h-3.5 w-3.5" /></Button>
      </div>
      <ConfirmDialog open={confirm} onOpenChange={setConfirm} title="Excluir molde?" description={`O molde "${t.name}" será removido dos canais associados.`}
        confirmLabel="Excluir" destructive loading={action.isPending} onConfirm={() => run("delete")} />
    </div>
  );
}

export default function MoldesPage() {
  const cat = useTemplatesCatalog();
  const list = useTemplates();
  const channels = useYoutubeChannels();
  const [editing, setEditing] = React.useState<Draft | null>(null);

  if (cat.isError || list.isError) return <ErrorAlert error={cat.error ?? list.error} />;
  if (!cat.data || !list.data) return <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-48 rounded-2xl" />)}</div>;
  const catalog = cat.data;
  if (editing) return <Editor key={editing.id ?? "new"} initial={editing} cat={catalog} onClose={() => setEditing(null)} />;

  const items = list.data.items;
  const names = new Map((channels.data?.items ?? []).map((c) => [c.id, c.title]));
  const channelName = (id: string) => names.get(id) ?? "canal";
  const full = items.length >= catalog.max_templates;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Moldes</h1>
          <p className="text-sm text-fg-muted">Presets de roteiro, narração, edição e identidade visual para reutilizar nos seus canais.</p>
        </div>
        <Button disabled={full} onClick={() => setEditing(fromTemplate(null, catalog))}><Plus className="mr-1.5 h-4 w-4" />Novo molde</Button>
      </div>
      {items.length === 0 ? (
        <div className="flex flex-col items-center rounded-2xl border border-dashed border-line bg-card p-10 text-center">
          <Layers className="mb-3 h-8 w-8 text-brand-light" />
          <p className="font-medium">Nenhum molde ainda</p>
          <p className="mb-4 max-w-md text-sm text-fg-muted">Crie um molde para padronizar o estilo dos vídeos de cada canal.</p>
          <Button onClick={() => setEditing(fromTemplate(null, catalog))}><Plus className="mr-1.5 h-4 w-4" />Criar primeiro molde</Button>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((t) => <TemplateCard key={t.id} t={t} cat={catalog} channelName={channelName} onEdit={() => setEditing(fromTemplate(t, catalog))} />)}
        </div>
      )}
    </div>
  );
}
