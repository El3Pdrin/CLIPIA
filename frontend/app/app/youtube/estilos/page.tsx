"use client";
import * as React from "react";
import Link from "next/link";
import { Check, Info, Loader2, Palette, Sparkles, Trash2, Upload, Wand2 } from "lucide-react";
import { ErrorAlert, errorMessage } from "@/components/api-error";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { SwitchField } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { useJob } from "@/hooks/use-projects";
import {
  useAnalyzeStyle,
  useApplyStyle,
  useCreateCustomStyle,
  useDeleteCustomStyle,
  useStyles,
  useTemplates,
  useUpdateCustomStyle,
} from "@/hooks/use-youtube";
import type { EditingStyle, StyleConfig } from "@/lib/types";
import { formatCredits } from "@/lib/format";

const TRANSITION: Record<string, string> = {
  corte_seco: "Corte seco", fade: "Fade", zoom: "Zoom", deslize: "Deslize", glitch: "Glitch", whip_pan: "Whip pan", dinamicas: "Dinâmicas",
};
const MOOD: Record<string, string> = {
  epica: "Épica", misteriosa: "Misteriosa", calma: "Calma", energetica: "Energética", tensa: "Tensa", inspiradora: "Inspiradora",
  divertida: "Divertida", corporativa: "Corporativa",
};
const CAPTION: Record<string, string> = {
  classica: "Clássica", destaque_palavra: "Destaque por palavra", karaoke: "Karaokê", caixa: "Caixa", minimalista: "Minimalista",
};

/** Demonstração gerada a partir da configuração real do estilo (paleta, tipografia, legenda e ritmo de cortes). */
function StylePreview({ c, title, animate = false }: { c: StyleConfig; title: string; animate?: boolean }) {
  const [a, b, d, e] = [c.palette[0] ?? "#111", c.palette[1] ?? "#7628D9", c.palette[2] ?? c.palette[1] ?? "#B77AFF", c.palette.at(-1) ?? "#FFF"];
  const beat = Math.max(0.5, 60 / Math.max(1, c.pace.cuts_per_minute));
  const cap = c.captions;
  return (
    <div className="relative aspect-video w-full overflow-hidden rounded-xl border border-line" style={{ background: a }}>
      <div className="absolute inset-0" style={{
        background: `linear-gradient(135deg, ${a} 10%, ${b} 60%, ${d})`,
        animation: animate ? `stylepulse ${beat * 2}s steps(2, jump-none) infinite` : undefined,
      }} />
      <div className="absolute inset-y-0 right-0 w-1/3 opacity-40" style={{ background: `radial-gradient(circle at 60% 40%, ${d}, transparent 70%)` }} />
      <p className="absolute left-3 top-3 max-w-[60%] truncate text-base font-bold leading-tight" style={{ fontFamily: `'${c.typography.heading}', sans-serif`, color: e }}>
        {title}
      </p>
      <div className="absolute left-3 top-9 flex gap-1">
        {c.palette.slice(0, 6).map((p, i) => <span key={i} className="h-2 w-5 rounded-full border border-white/20" style={{ background: p }} />)}
      </div>
      {cap.enabled && (
        <p className={`absolute inset-x-3 truncate whitespace-nowrap text-center text-[11px] font-semibold ${cap.position === "superior" ? "top-14" : cap.position === "centro" ? "top-1/2 -translate-y-1/2" : "bottom-2.5"}`}
          style={{ fontFamily: `'${c.typography.body}', sans-serif`, textTransform: cap.uppercase ? "uppercase" : undefined }}>
          <span className={cap.style === "caixa" ? "rounded bg-black/70 px-1.5 py-0.5" : ""} style={{ color: cap.color, textShadow: cap.style === "caixa" ? undefined : "0 1px 3px rgba(0,0,0,.8)" }}>
            sua <span style={{ color: cap.highlight_color }}>legenda</span> aqui
          </span>
        </p>
      )}
      <span className="absolute right-2 top-2 rounded bg-black/50 px-1.5 py-0.5 text-[10px] text-white/80">{c.pace.cuts_per_minute} cortes/min</span>
    </div>
  );
}

function Detail({ label, items }: { label: string; items: string[] | string }) {
  const list = Array.isArray(items) ? items : [items];
  if (!list.filter(Boolean).length) return null;
  return (
    <div>
      <dt className="text-xs text-fg-muted">{label}</dt>
      <dd className="mt-0.5 text-sm">{list.filter(Boolean).join(" · ")}</dd>
    </div>
  );
}

function ApplyDialog({ style, open, onOpenChange }: { style: EditingStyle; open: boolean; onOpenChange: (v: boolean) => void }) {
  const templates = useTemplates();
  const apply = useApplyStyle();
  const [templateId, setTemplateId] = React.useState("");
  const [merge, setMerge] = React.useState(true);
  const items = templates.data?.items ?? [];
  const selected = templateId || items[0]?.id || "";
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogTitle>Aplicar “{style.label}”</DialogTitle>
        <DialogDescription>O estilo passa a ser usado nas produções feitas com o molde escolhido.</DialogDescription>
        {templates.isLoading ? (
          <Skeleton className="mt-4 h-10" />
        ) : items.length === 0 ? (
          <p className="mt-4 text-sm text-fg-muted">
            Você ainda não tem moldes. <Link href="/app/youtube/moldes" className="text-brand-light underline">Crie um molde</Link> para aplicar estilos.
          </p>
        ) : (
          <div className="mt-4 space-y-4">
            <div className="space-y-1.5">
              <Label>Molde</Label>
              <NativeSelect value={selected} onChange={(e) => setTemplateId(e.target.value)}>
                {items.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </NativeSelect>
            </div>
            <SwitchField checked={merge} onCheckedChange={setMerge} label="Também aplicar paleta, tipografia, legendas, transições e trilha do estilo" />
          </div>
        )}
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button disabled={!selected} loading={apply.isPending} onClick={() =>
            apply.mutate({ key: style.key, templateId: selected, merge }, {
              onSuccess: (t) => { toast.success(`Estilo aplicado ao molde “${t.name}”.`); onOpenChange(false); },
              onError: (e) => toast.error("Não foi possível aplicar", errorMessage(e)),
            })}>
            Aplicar
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function DetailsDialog({ style, open, onOpenChange }: { style: EditingStyle; open: boolean; onOpenChange: (v: boolean) => void }) {
  const c = style.config;
  if (!c) return null;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogTitle>{style.label}</DialogTitle>
        <DialogDescription>{style.description}</DialogDescription>
        <div className="mt-4"><StylePreview c={c} title={style.label} animate /></div>
        <dl className="mt-5 grid gap-4 sm:grid-cols-2">
          <Detail label="Ritmo de edição" items={`${c.pace.label || "—"} (${c.pace.cuts_per_minute} cortes/min)`} />
          <Detail label="Tipografia" items={`${c.typography.heading} / ${c.typography.body}`} />
          <Detail label="Legendas" items={`${CAPTION[c.captions.style] ?? c.captions.style}, ${c.captions.position}${c.captions.uppercase ? ", caixa alta" : ""}`} />
          <Detail label="Transição principal" items={TRANSITION[c.transition] ?? c.transition} />
          <Detail label="Transições" items={c.transitions} />
          <Detail label="Animações" items={c.animations} />
          <Detail label="Composição" items={c.composition} />
          <Detail label="Elementos gráficos" items={c.graphic_elements} />
          <Detail label="Texturas" items={c.textures} />
          <Detail label="Efeitos" items={c.effects} />
          <Detail label="Movimentos de câmera" items={c.camera_movements} />
          <Detail label="Trilha sonora" items={c.music.enabled ? `${MOOD[c.music.mood] ?? c.music.mood} · volume ${c.music.volume}%` : "Sem trilha"} />
        </dl>
        <div className="mt-4 flex flex-wrap gap-1.5">
          {c.palette.map((p) => <span key={p} className="inline-flex items-center gap-1.5 rounded-md border border-line px-2 py-0.5 text-xs"><span className="h-3 w-3 rounded" style={{ background: p }} />{p}</span>)}
        </div>
      </DialogContent>
    </Dialog>
  );
}

function StyleCard({ style, children }: { style: EditingStyle; children?: React.ReactNode }) {
  const [details, setDetails] = React.useState(false);
  const [apply, setApply] = React.useState(false);
  const c = style.config;
  return (
    <div className="flex flex-col rounded-2xl border border-line bg-card p-4">
      {c ? (
        <StylePreview c={c} title={style.label} />
      ) : (
        <div className="grid aspect-video grid-cols-3 gap-1 overflow-hidden rounded-xl border border-line bg-bg">
          {(style.reference?.frames ?? []).slice(0, 3).map((f, i) => (
            // eslint-disable-next-line @next/next/no-img-element
            <img key={i} src={f} alt={`Quadro ${i + 1} da referência`} className="h-full w-full object-cover" />
          ))}
        </div>
      )}
      <div className="mt-3 flex items-start justify-between gap-2">
        <h3 className="font-semibold">{style.label}</h3>
        {!style.builtin && style.status && style.status !== "ready" && (
          <Badge variant={style.status === "failed" ? "destructive" : "warning"}>
            {style.status === "failed" ? "Falhou" : style.status === "analyzing" ? "Analisando" : "Aguardando análise"}
          </Badge>
        )}
        {style.is_mock && <Badge variant="secondary">Demonstração</Badge>}
      </div>
      {style.description && <p className="mt-1 line-clamp-2 text-xs text-fg-muted">{style.description}</p>}
      {style.characteristics.length > 0 && (
        <ul className="mt-2 flex flex-wrap gap-1">
          {style.characteristics.slice(0, 3).map((ch) => <li key={ch} className="rounded-full border border-line px-2 py-0.5 text-[11px] text-fg-muted">{ch}</li>)}
        </ul>
      )}
      <div className="mt-auto flex flex-wrap gap-2 pt-4">
        {c && (
          <>
            <Button size="sm" onClick={() => setApply(true)}><Check className="size-3.5" />Aplicar</Button>
            <Button size="sm" variant="outline" onClick={() => setDetails(true)}><Info className="size-3.5" />Configurações</Button>
          </>
        )}
        {children}
      </div>
      {c && <DetailsDialog style={style} open={details} onOpenChange={setDetails} />}
      {c && apply && <ApplyDialog style={style} open={apply} onOpenChange={setApply} />}
    </div>
  );
}

function CustomActions({ style, cost, onChanged }: { style: EditingStyle; cost: number; onChanged: () => void }) {
  const analyze = useAnalyzeStyle();
  const del = useDeleteCustomStyle();
  const [confirm, setConfirm] = React.useState(false);
  const [remove, setRemove] = React.useState(false);
  const [jobId, setJobId] = React.useState<string | null>(null);
  const job = useJob(jobId, (j) => {
    setJobId(null);
    if (j.status === "succeeded") toast.success("Estilo criado a partir da referência");
    else toast.error("A análise não foi concluída", j.error_message ?? undefined);
    onChanged();
  });
  const busy = analyze.isPending || jobId !== null;
  return (
    <>
      {style.status !== "ready" && (
        <Button size="sm" variant="outline" disabled={busy} onClick={() => setConfirm(true)}>
          {busy ? <Loader2 className="size-3.5 animate-spin" /> : <Sparkles className="size-3.5" />}
          {busy ? `Analisando${job.data ? ` ${job.data.progress}%` : "…"}` : style.status === "failed" ? "Tentar de novo" : "Analisar com IA"}
        </Button>
      )}
      <Button size="sm" variant="ghost" aria-label="Excluir estilo" onClick={() => setRemove(true)}><Trash2 className="size-3.5" /></Button>
      <Dialog open={confirm} onOpenChange={setConfirm}>
        <DialogContent className="max-w-md">
          <DialogTitle>Criar estilo com IA</DialogTitle>
          <DialogDescription>
            A IA analisa os quadros da referência e cria um preset original (sem copiar marcas, personagens ou obras). Custo: <b>{formatCredits(cost)}</b>, debitados da sua carteira. Em caso de falha técnica, os créditos são devolvidos.
          </DialogDescription>
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setConfirm(false)}>Cancelar</Button>
            <Button loading={analyze.isPending} onClick={() =>
              analyze.mutate(style.id!, {
                onSuccess: (j) => {
                  setConfirm(false);
                  if (j.status === "queued" || j.status === "running") setJobId(j.id);
                  else {
                    if (j.status === "succeeded") toast.success("Estilo criado a partir da referência");
                    else toast.error("A análise não foi concluída", j.error_message ?? undefined);
                    onChanged();
                  }
                },
                onError: (e) => toast.error("Não foi possível analisar", errorMessage(e)),
              })}>
              Confirmar ({formatCredits(cost)})
            </Button>
          </div>
        </DialogContent>
      </Dialog>
      <ConfirmDialog open={remove} onOpenChange={setRemove} title="Excluir estilo?" description={`"${style.label}" será removido dos moldes que o utilizam.`}
        confirmLabel="Excluir" destructive loading={del.isPending}
        onConfirm={() => del.mutate(style.id!, {
          onSuccess: () => { toast.success("Estilo excluído."); setRemove(false); },
          onError: (e) => toast.error(errorMessage(e)),
        })} />
    </>
  );
}

function RenameButton({ style }: { style: EditingStyle }) {
  const update = useUpdateCustomStyle();
  const [open, setOpen] = React.useState(false);
  const [name, setName] = React.useState(style.label);
  return (
    <>
      <Button size="sm" variant="ghost" onClick={() => { setName(style.label); setOpen(true); }}>Renomear</Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-sm">
          <DialogTitle>Renomear estilo</DialogTitle>
          <Input className="mt-4" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setOpen(false)}>Cancelar</Button>
            <Button disabled={!name.trim()} loading={update.isPending} onClick={() =>
              update.mutate({ id: style.id!, body: { name: name.trim() } }, {
                onSuccess: () => { toast.success("Estilo renomeado."); setOpen(false); },
                onError: (e) => toast.error(errorMessage(e)),
              })}>Salvar</Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}

function NewCustomStyle({ disabled }: { disabled: boolean }) {
  const create = useCreateCustomStyle();
  const [open, setOpen] = React.useState(false);
  const [files, setFiles] = React.useState<File[]>([]);
  const [name, setName] = React.useState("");
  const [notes, setNotes] = React.useState("");
  const video = files.some((f) => f.type.startsWith("video/"));
  const invalid = files.length === 0 || files.length > 6 || (video && files.length > 1);
  return (
    <>
      <Button disabled={disabled} onClick={() => setOpen(true)}><Wand2 className="size-4" />Estilo personalizado</Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="max-w-lg">
          <DialogTitle>Novo estilo a partir de referência</DialogTitle>
          <DialogDescription>
            Envie um vídeo curto (até 200 MB) ou de 1 a 6 imagens (PNG, JPG ou WEBP) que representem o visual desejado. Depois, a IA cria um preset original.
          </DialogDescription>
          <div className="mt-4 space-y-4">
            <label className="flex cursor-pointer flex-col items-center gap-2 rounded-xl border border-dashed border-line bg-bg p-6 text-center text-sm text-fg-muted hover:text-fg">
              <Upload className="size-5" />
              {files.length ? `${files.length} arquivo(s) selecionado(s)` : "Escolher vídeo ou imagens"}
              <input type="file" hidden multiple accept="video/mp4,video/quicktime,video/webm,image/png,image/jpeg,image/webp"
                onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
            </label>
            {video && files.length > 1 && <p className="text-xs text-red-400">Envie apenas um vídeo, sem imagens junto.</p>}
            {files.length > 6 && <p className="text-xs text-red-400">No máximo 6 imagens.</p>}
            <div className="space-y-1.5"><Label>Nome (opcional)</Label><Input value={name} maxLength={120} onChange={(e) => setName(e.target.value)} placeholder="A IA sugere um nome se ficar em branco" /></div>
            <div className="space-y-1.5"><Label>Observações (opcional)</Label><Textarea rows={2} maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Ex.: quero algo mais calmo e com legendas grandes" /></div>
          </div>
          <div className="mt-5 flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setOpen(false)}>Cancelar</Button>
            <Button disabled={invalid} loading={create.isPending} onClick={() =>
              create.mutate({ files, name, notes }, {
                onSuccess: () => {
                  toast.success("Referência enviada. Agora é só analisar com IA.");
                  setOpen(false); setFiles([]); setName(""); setNotes("");
                },
                onError: (e) => toast.error("Não foi possível enviar", errorMessage(e)),
              })}>
              Enviar referência
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}

export default function EstilosPage() {
  const styles = useStyles();
  if (styles.isError) return <ErrorAlert error={styles.error} />;
  if (!styles.data) return <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{[0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-72 rounded-2xl" />)}</div>;
  const { builtin, custom, analysis_cost, max_custom } = styles.data;
  return (
    <div className="space-y-8">
      <style>{"@keyframes stylepulse{0%{filter:none}50%{filter:hue-rotate(18deg) brightness(1.12)}}"}</style>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Estilos de Edição</h1>
          <p className="text-sm text-fg-muted">Cada estilo é uma configuração completa de produção. Aplique a um molde para usar nos seus vídeos.</p>
        </div>
        <NewCustomStyle disabled={custom.length >= max_custom} />
      </div>

      {custom.length > 0 && (
        <section>
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wide text-brand-light"><Sparkles className="size-4" />Meus estilos</h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {custom.map((s) => (
              <StyleCard key={s.key} style={s}>
                <CustomActions style={s} cost={analysis_cost} onChanged={() => styles.refetch()} />
                <RenameButton style={s} />
              </StyleCard>
            ))}
          </div>
        </section>
      )}

      <section>
        <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold uppercase tracking-wide text-brand-light"><Palette className="size-4" />Biblioteca</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {builtin.map((s) => <StyleCard key={s.key} style={s} />)}
        </div>
      </section>
    </div>
  );
}
