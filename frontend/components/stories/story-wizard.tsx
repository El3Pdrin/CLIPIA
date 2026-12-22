"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Coins, GraduationCap, Rocket, Smile, Sparkles, Users, Wand2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { FieldError, Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/select";
import { ErrorAlert } from "@/components/api-error";
import { useCreateProject } from "@/hooks/use-projects";
import { useCharacters } from "@/hooks/use-misc";
import { usePricing } from "@/hooks/use-credits";
import { api } from "@/lib/api";
import { STORY_DURATIONS } from "@/lib/constants";
import { formatCredits } from "@/lib/format";
import type { Job, StoryScriptIn } from "@/lib/types";
import { Art, type ArtVariant } from "@/components/landing/art";
import { cn } from "@/lib/utils";

export const STYLES = ["cinematográfico", "anime", "aquarela", "realista", "cartoon 3D", "noir", "fantasia", "documentário"];

const DURATION_LABEL: Record<number, string> = { 30: "30 segundos", 60: "1 minuto", 120: "2 minutos", 300: "5 minutos" };

// Modelos de inspiração: apenas preenchem o campo de ideia (ilustrações, não resultados gerados).
const INSPIRATIONS: { name: string; desc: string; icon: typeof Wand2; art: ArtVariant; prompt: string }[] = [
  { name: "História de fantasia", desc: "Magia, reinos e criaturas", icon: Wand2, art: "fantasy",
    prompt: "Uma jovem aprendiz de feiticeira encontra um dragão filhote ferido na floresta encantada e precisa escondê-lo do reino enquanto aprende a controlar sua magia." },
  { name: "Ficção científica", desc: "Futuro, espaço e tecnologia", icon: Rocket, art: "robot",
    prompt: "Uma astronauta solitária em uma estação espacial recebe um sinal misterioso vindo de um planeta desconhecido e decide investigar, descobrindo uma civilização escondida." },
  { name: "Personagens animados", desc: "Aventuras divertidas e fofas", icon: Smile, art: "creature",
    prompt: "Um robô de cozinha atrapalhado sonha em ser chef e participa de uma competição de culinária na cidade, aprendendo que seus erros podem virar receitas incríveis." },
  { name: "Vídeo educativo", desc: "Explique algo de forma visual", icon: GraduationCap, art: "environment",
    prompt: "Uma gota de água conta, de forma divertida, sua viagem pelo ciclo da água: evaporação, formação das nuvens, chuva e o retorno aos rios e oceanos." },
];

const schema = z.object({
  prompt: z.string().trim().min(10, "Descreva sua ideia com pelo menos 10 caracteres").max(4000, "Máximo 4000 caracteres"),
  duration_seconds: z.union([z.literal(30), z.literal(60), z.literal(120), z.literal(300)]),
  style: z.string().min(1).max(60),
  aspect: z.enum(["9:16", "1:1", "16:9"]),
  language: z.string(),
  character_ids: z.array(z.string()).max(6, "Selecione no máximo 6 personagens"),
});
type Values = z.infer<typeof schema>;

export function StoryWizard() {
  const router = useRouter();
  const pricing = usePricing();
  const characters = useCharacters();
  const create = useCreateProject();
  const [error, setError] = React.useState<unknown>(null);
  const [busy, setBusy] = React.useState(false);
  const prices = pricing.data?.story ?? {};
  const { register, handleSubmit, formState, control, setValue } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { prompt: "", duration_seconds: 60, style: "cinematográfico", aspect: "9:16", language: "pt-BR", character_ids: [] },
  });
  const onSubmit = handleSubmit(async (v) => {
    setBusy(true);
    setError(null);
    try {
      const title = v.prompt.trim().slice(0, 60) + (v.prompt.trim().length > 60 ? "…" : "");
      const project = await create.mutateAsync({ type: "stories", title });
      const body: StoryScriptIn = { ...v };
      await api<Job>(`/stories/projects/${project.id}/script`, { method: "POST", body });
      router.push(`/app/projetos/${project.id}`);
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  });
  const e = formState.errors;
  return (
    <form onSubmit={onSubmit} noValidate className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_360px]">
      <Card className="p-5 sm:p-8">
        <Label htmlFor="prompt" className="text-[22px] font-semibold leading-tight tracking-[-0.02em]">Qual é a sua história?</Label>
        <p className="mt-2 max-w-2xl text-sm text-fg-muted">Descreva a ideia, o tom e os principais acontecimentos. O roteiro é gerado gratuitamente e você pode editá-lo antes de gerar o vídeo.</p>
        <Textarea id="prompt" rows={8} className="mt-5 min-h-[200px] p-4 text-base" placeholder="Ex.: Uma jovem astronauta descobre um jardim secreto em Marte…" aria-invalid={!!e.prompt} {...register("prompt")} />
        <FieldError message={e.prompt?.message} />
        <div className="mt-7">
          <p className="text-[15px] font-semibold">Modelos de inspiração</p>
          <p className="mt-0.5 text-xs text-fg-muted">Escolha um modelo para preencher a ideia com uma sugestão editável. Nada é gerado até você confirmar.</p>
          <div className="mt-3 grid grid-cols-2 gap-3 xl:grid-cols-4">
            {INSPIRATIONS.map((m) => (
              <button key={m.name} type="button" onClick={() => setValue("prompt", m.prompt, { shouldValidate: true, shouldDirty: true })}
                className="lift group flex flex-col overflow-hidden rounded-xl border border-line bg-bg2 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand">
                <span aria-hidden className="relative block h-24 overflow-hidden">
                  <span className="absolute inset-0 transition-transform duration-500 group-hover:scale-[1.05]"><Art variant={m.art} /></span>
                  <span className="absolute bottom-2 left-2 flex size-7 items-center justify-center rounded-lg bg-black/70 text-fg"><m.icon className="size-3.5" /></span>
                </span>
                <span className="p-3">
                  <span className="block text-sm font-medium">{m.name}</span>
                  <span className="mt-0.5 block text-[11px] leading-snug text-fg-muted">{m.desc}</span>
                </span>
              </button>
            ))}
          </div>
        </div>
      </Card>

      <div className="flex flex-col gap-4 lg:sticky lg:top-20">
      <Card className="divide-y divide-line-soft">
      <div className="p-5">
        <p className="text-sm font-medium">Duração</p>
        <Controller
          control={control}
          name="duration_seconds"
          render={({ field }) => (
            <div className="mt-3 grid grid-cols-2 gap-2" role="radiogroup" aria-label="Duração">
              {STORY_DURATIONS.map((d) => (
                <button
                  type="button"
                  key={d}
                  role="radio"
                  aria-checked={field.value === d}
                  onClick={() => field.onChange(d)}
                  className={cn(
                    "rounded-[10px] border p-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand",
                    field.value === d ? "border-brand bg-card-2" : "border-line bg-bg2 hover:border-[#3a3a3a]",
                  )}
                >
                  <p className="text-sm font-medium">{DURATION_LABEL[d]}</p>
                  <p className="mt-1 flex items-center gap-1 text-xs text-fg-muted">
                    <Coins className="size-3" /> {prices[String(d)] != null ? formatCredits(prices[String(d)]) : "—"}
                  </p>
                </button>
              ))}
            </div>
          )}
        />
      </div>

      <div className="grid gap-4 p-5 sm:grid-cols-2">
        <div className="flex flex-col gap-2">
          <Label htmlFor="style">Estilo visual</Label>
          <NativeSelect id="style" {...register("style")}>
            {STYLES.map((s) => (
              <option key={s} value={s}>
                {s.charAt(0).toUpperCase() + s.slice(1)}
              </option>
            ))}
          </NativeSelect>
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="aspect">Formato</Label>
          <NativeSelect id="aspect" {...register("aspect")}>
            <option value="9:16">Vertical 9:16</option>
            <option value="1:1">Quadrado 1:1</option>
            <option value="16:9">Horizontal 16:9</option>
          </NativeSelect>
        </div>
      </div>

      <div className="p-5">
        <div className="flex items-center justify-between gap-2">
          <p className="text-sm font-medium">Personagens (opcional)</p>
          <Link href="/app/personagens" className="text-xs text-brand-light hover:underline">
            Gerenciar personagens
          </Link>
        </div>
        <Controller
          control={control}
          name="character_ids"
          render={({ field }) => (
            <div className="mt-3 flex flex-wrap gap-2">
              {characters.data?.length ? (
                characters.data.map((c) => {
                  const on = field.value.includes(c.id);
                  return (
                    <button
                      type="button"
                      key={c.id}
                      aria-pressed={on}
                      onClick={() => field.onChange(on ? field.value.filter((x) => x !== c.id) : [...field.value, c.id])}
                      className={cn(
                        "rounded-full border px-3 py-1.5 text-sm transition-colors",
                        on ? "border-brand bg-card-2 text-fg" : "border-line bg-bg2 text-fg-muted hover:text-fg",
                      )}
                    >
                      {c.name}
                    </button>
                  );
                })
              ) : (
                <p className="flex items-center gap-2 text-sm text-fg-muted">
                  <Users className="size-4" /> Nenhum personagem cadastrado.
                </p>
              )}
            </div>
          )}
        />
        <FieldError message={e.character_ids?.message} />
      </div>
      </Card>

      {error ? <ErrorAlert error={error} /> : null}
        <Button type="submit" size="lg" className="w-full" loading={busy}>
          <Sparkles /> Gerar roteiro grátis
        </Button>
      </div>
    </form>
  );
}
