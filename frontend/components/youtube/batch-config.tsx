"use client";
import { Label } from "@/components/ui/label";
import { VoiceSelect } from "@/components/youtube/voice-select";
import { NativeSelect } from "@/components/ui/select";
import { useStyles, useTemplates, useYoutubeChannels } from "@/hooks/use-youtube";
import type { BatchConfig, BatchStatus } from "@/lib/types";

export const BATCH_STATUS: Record<BatchStatus, [string, "secondary" | "info" | "warning" | "success" | "destructive"]> = {
  draft: ["Rascunho", "secondary"], running: ["Em andamento", "info"], paused: ["Pausado", "warning"], completed: ["Concluído", "success"],
  cancelled: ["Cancelado", "secondary"],
};

export const DEFAULT_BATCH_CONFIG: BatchConfig = {
  template_id: null, style_key: null, duration_seconds: 480, language: "pt-BR", voice: "", speech_rate: 1, aspect: null, tone: null, extra: "",
};

const DURATIONS: [number, string][] = [[60, "1 min"], [180, "3 min"], [300, "5 min"], [480, "8 min"], [600, "10 min"], [900, "15 min"], [1200, "20 min"]];

/** Configuração comum a todos os vídeos do lote: molde, estilo, duração, idioma, voz e formato. */
export function BatchConfigFields({ value, onChange, channelId, onChannel }: {
  value: BatchConfig; onChange: (v: BatchConfig) => void; channelId: string; onChannel: (id: string) => void;
}) {
  const channels = useYoutubeChannels();
  const templates = useTemplates();
  const styles = useStyles();
  const set = (p: Partial<BatchConfig>) => onChange({ ...value, ...p });
  const chans = (channels.data?.items ?? []).filter((c) => c.status !== "disconnected");
  const tpls = templates.data?.items ?? [];
  const styleList = [...(styles.data?.custom ?? []).filter((s) => s.status === "ready"), ...(styles.data?.builtin ?? [])];
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      <div className="space-y-1.5"><Label>Canal</Label>
        <NativeSelect value={channelId} onChange={(e) => onChannel(e.target.value)}>
          <option value="">Sem canal</option>
          {chans.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
        </NativeSelect></div>
      <div className="space-y-1.5"><Label>Molde</Label>
        <NativeSelect value={value.template_id ?? ""} onChange={(e) => set({ template_id: e.target.value || null })}>
          <option value="">Padrão do canal / nenhum</option>
          {tpls.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        </NativeSelect></div>
      <div className="space-y-1.5"><Label>Estilo de edição</Label>
        <NativeSelect value={value.style_key ?? ""} onChange={(e) => set({ style_key: e.target.value || null })}>
          <option value="">Do molde</option>
          {styleList.map((s) => <option key={s.key} value={s.key}>{s.label}{s.builtin ? "" : " (personalizado)"}</option>)}
        </NativeSelect></div>
      <div className="space-y-1.5"><Label>Duração de cada vídeo</Label>
        <NativeSelect value={value.duration_seconds} onChange={(e) => set({ duration_seconds: Number(e.target.value) })}>
          {DURATIONS.map(([s, l]) => <option key={s} value={s}>{l}</option>)}
        </NativeSelect></div>
      <div className="space-y-1.5"><Label>Idioma</Label>
        <NativeSelect value={value.language} onChange={(e) => set({ language: e.target.value })}>
          <option value="pt-BR">Português (Brasil)</option><option value="pt-PT">Português (Portugal)</option><option value="en-US">Inglês</option><option value="es">Espanhol</option>
        </NativeSelect></div>
      <div className="space-y-1.5"><Label>Formato</Label>
        <NativeSelect value={value.aspect ?? ""} onChange={(e) => set({ aspect: e.target.value || null })}>
          <option value="">Do molde</option><option value="16:9">16:9 (horizontal)</option><option value="9:16">9:16 (vertical)</option><option value="1:1">1:1</option>
        </NativeSelect></div>
      <div className="space-y-1.5 sm:col-span-2"><Label>Voz</Label>
        <VoiceSelect value={value.voice} language={value.language} onChange={(v) => set({ voice: v })} emptyLabel="Do molde" placeholder="Ex.: masculina, entusiasmada (vazio = do molde)" /></div>
      <div className="space-y-1.5"><Label>Velocidade da voz: {value.speech_rate.toFixed(2)}x</Label>
        <input type="range" min={0.5} max={2} step={0.05} value={value.speech_rate} onChange={(e) => set({ speech_rate: Number(e.target.value) })} className="w-full accent-[var(--color-brand)]" /></div>
    </div>
  );
}
