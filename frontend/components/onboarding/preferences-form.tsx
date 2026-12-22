"use client";
import * as React from "react";
import { ErrorAlert } from "@/components/api-error";
import { Choices } from "@/components/onboarding/choices";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toast";
import { useOnboarding, useSaveOnboarding } from "@/hooks/use-onboarding";
import { DIFFICULTIES, GOALS, TOOLS, USAGE, toggle, type OnboardingAnswers } from "@/lib/onboarding";

function Form({ initial }: { initial: OnboardingAnswers }) {
  const save = useSaveOnboarding();
  const [a, setA] = React.useState(initial);
  const set = (patch: Partial<OnboardingAnswers>) => setA((v) => ({ ...v, ...patch }));
  const groups = [
    { name: "usage", label: "Como você utiliza o CLIPIA", options: USAGE, value: a.usage, onSelect: (v: string) => set({ usage: v }) },
    { name: "goals", label: "O que você deseja criar", options: GOALS, value: a.goals, multiple: true, onSelect: (v: string) => set({ goals: toggle(a.goals, v) }) },
    { name: "tools", label: "Ferramentas de interesse", options: TOOLS, value: a.tools, multiple: true, onSelect: (v: string) => set({ tools: toggle(a.tools, v) }) },
    { name: "difficulty", label: "Maior dificuldade ao criar com IA", options: DIFFICULTIES, value: a.difficulty, onSelect: (v: string) => set({ difficulty: v }) },
  ];
  return (
    <div className="flex flex-col gap-6">
      {groups.map((g) => (
        <div key={g.name} className="flex flex-col gap-2.5 [&_[role=group]]:justify-start [&_[role=radiogroup]]:justify-start">
          <Label asChild><span>{g.label}</span></Label>
          <Choices look="chip" {...g} />
        </div>
      ))}
      {save.error && <ErrorAlert error={save.error} />}
      <Button className="self-start" loading={save.isPending}
        onClick={() => save.mutate({ answers: { usage: a.usage, goals: a.goals, tools: a.tools, difficulty: a.difficulty } }, { onSuccess: () => toast.success("Preferências salvas.") })}>
        Salvar preferências
      </Button>
    </div>
  );
}

/** Revisão, em Configurações, das respostas dadas no onboarding. */
export function PreferencesForm() {
  const { data, error } = useOnboarding();
  if (error) return <ErrorAlert error={error} />;
  return data ? <Form initial={data.answers} /> : <Skeleton className="h-48" />;
}
