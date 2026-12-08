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
import { FALLBACK_STORY_PRICES, STORY_DURATIONS } from "@/lib/constants";
import { formatCredits } from "@/lib/format";
import type { Job, StoryScriptIn } from "@/lib/types";
import { cn } from "@/lib/utils";

export const STYLES = ["cinematográfico", "anime", "aquarela", "realista", "cartoon 3D", "noir", "fantasia", "documentário"];

const DURATION_LABEL: Record<number, string> = { 30: "30 segundos", 60: "1 minuto", 120: "2 minutos", 300: "5 minutos" };

// Modelos de inspiração: apenas preenchem o campo de ideia (ilustrações, não resultados gerados).
const INSPIRATIONS = [
  { name: "História de fantasia", desc: "Magia, reinos e criaturas", icon: Wand2, bg: "from-violet-600 to-fuchsia-500",
    prompt: "Uma jovem aprendiz de feiticeira encontra um dragão filhote ferido na floresta encantada e precisa escondê-lo do reino enquanto aprende a controlar sua magia." },
  { name: "Ficção científica", desc: "Futuro, espaço e tecnologia", icon: Rocket, bg: "from-indigo-600 to-cyan-500",
    prompt: "Uma astronauta solitária em uma estação espacial recebe um sinal misterioso vindo de um planeta desconhecido e decide investigar, descobrindo uma civilização escondida." },
  { name: "Personagens animados", desc: "Aventuras divertidas e fofas", icon: Smile, bg: "from-pink-500 to-amber-400",
    prompt: "Um robô de cozinha atrapalhado sonha em ser chef e participa de uma competição de culinária na cidade, aprendendo que seus erros podem virar receitas incríveis." },
  { name: "Vídeo educativo", desc: "Explique algo de forma visual", icon: GraduationCap, bg: "from-emerald-600 to-teal-400",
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
  const prices = pricing.data?.story ?? FALLBACK_STORY_PRICES;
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
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-6">
      <Card className="p-6">
        <Label htmlFor="prompt" className="text-base">Qual é a sua história?</Label>
        <p className="mt-1 text-sm text-fg-muted">Descreva a ideia, o tom e os principais acontecimentos. O roteiro é gerado gratuitamente e você pode editá-lo antes de gerar o vídeo.</p>
        <div className="mt-4">
          <p className="text-xs font-semibold uppercase tracking-wider text-fg-muted">Modelos de inspiração</p>
          <p className="mt-0.5 text-xs text-fg-muted">Escolha um modelo para preencher a ideia com uma sugestão editável. Nada é gerado até você confirmar.</p>
          <div className="mt-2 grid grid-cols-2 gap-2 lg:grid-cols-4">
            {INSPIRATIONS.map((m) => (
              <button key={m.name} type="button" onClick={() => setValue("prompt", m.prompt, { shouldValidate: true, shouldDirty: true })}
                className="lift group flex flex-col overflow-hidden rounded-xl border border-line bg-card-2/50 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand">
                <span aria-hidden className={`flex h-16 items-center justify-center bg-gradient-to-br ${m.bg}`}>
                  <m.icon className="size-6 text-white/90 transition-transform duration-200 group-hover:scale-110" />
                </span>
                <span className="p-2.5">
                  <span className="block text-sm font-medium">{m.name}</span>
                  <span className="mt-0.5 block text-[11px] leading-snug text-fg-muted">{m.desc}</span>
                </span>
              </button>
            ))}
          </div>
        </div>
        <Textarea id="prompt" rows={5} className="mt-3" placeholder="Ex.: Uma jovem astronauta descobre um jardim secreto em Marte…" aria-invalid={!!e.prompt} {...register("prompt")} />
        <FieldError message={e.prompt?.message} />
      </Card>

      <Card className="p-6">
        <p className="font-medium">Duração</p>
        <Controller
          control={control}
          name="duration_seconds"
          render={({ field }) => (
            <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4" role="radiogroup" aria-label="Duração">
              {STORY_DURATIONS.map((d) => (
                <button
                  type="button"
                  key={d}
                  role="radio"
                  aria-checked={field.value === d}
                  onClick={() => field.onChange(d)}
                  className={cn(
                    "rounded-xl border p-4 text-left transition-colors",
                    field.value === d ? "border-brand bg-brand/15" : "border-line bg-bg2 hover:border-brand/40",
                  )}
                >
                  <p className="font-medium">{DURATION_LABEL[d]}</p>
                  <p className="mt-1 flex items-center gap-1 text-xs text-fg-muted">
                    <Coins className="size-3" /> {prices[String(d)] != null ? formatCredits(prices[String(d)]) : "—"}
                  </p>
                </button>
              ))}
            </div>
          )}
        />
      </Card>

      <Card className="grid gap-4 p-6 sm:grid-cols-2">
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
      </Card>

      <Card className="p-6">
        <div className="flex items-center justify-between">
          <p className="font-medium">Personagens (opcional)</p>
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
                        on ? "border-brand bg-brand/20 text-fg" : "border-line bg-bg2 text-fg-muted hover:text-fg",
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
      </Card>

      {error ? <ErrorAlert error={error} /> : null}
      <div className="flex justify-end">
        <Button type="submit" size="lg" loading={busy}>
          <Sparkles /> Gerar roteiro grátis
        </Button>
      </div>
    </form>
  );
}
