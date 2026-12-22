"use client";
import * as React from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, Loader2, LogOut, XCircle } from "lucide-react";
import { ErrorAlert } from "@/components/api-error";
import { UserAvatar } from "@/components/community/user-avatar";
import { Choices } from "@/components/onboarding/choices";
import { VisualPanel } from "@/components/onboarding/visual";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { meKey, useLogout, useUpdateProfile } from "@/hooks/use-auth";
import { useAccess } from "@/hooks/use-credits";
import { useCompleteOnboarding, usePromoCode, useSaveOnboarding, useUsernameAvailable } from "@/hooks/use-onboarding";
import { formatDate } from "@/lib/format";
import { DIFFICULTIES, GOALS, SOURCES, TOOLS, TOTAL_STEPS, USAGE, canContinue, toggle, type Onboarding, type OnboardingAnswers } from "@/lib/onboarding";
import type { Me } from "@/lib/types";
import { cn } from "@/lib/utils";

const HEADINGS: [string, string][] = [
  ["Como você pretende utilizar o CLIPIA?", "Queremos entender como você pretende aproveitar nossa plataforma."],
  ["O que você deseja criar com o CLIPIA?", "Selecione os objetivos que mais combinam com você."],
  ["Quais ferramentas você deseja experimentar no CLIPIA?", "Escolha as ferramentas que mais despertam seu interesse."],
  ["Como você conheceu o CLIPIA?", "Queremos saber como você chegou até aqui."],
  ["Qual é sua maior dificuldade ao criar com IA?", "Queremos entender o que podemos ajudar você a superar."],
  ["Escolha seu nome de usuário", "Esse será seu identificador dentro do CLIPIA."],
  ["Estamos quase lá!", "Finalize sua configuração para começar a utilizar o CLIPIA."],
];
const USERNAME = /^[a-z0-9_.]{3,30}$/;

function Progress({ step }: { step: number }) {
  return (
    <div className="flex flex-1 items-center gap-3">
      <div role="progressbar" aria-label="Progresso da configuração" aria-valuemin={1} aria-valuemax={TOTAL_STEPS} aria-valuenow={step} className="flex flex-1 gap-1.5">
        {Array.from({ length: TOTAL_STEPS }).map((_, i) => (
          <span key={i} className={cn("h-1 flex-1 rounded-full transition-colors duration-300", i < step ? "bg-brand" : "bg-line")} />
        ))}
      </div>
      <span className="text-xs tabular-nums text-fg-muted">{step} de {TOTAL_STEPS}</span>
    </div>
  );
}

function UsernameStatus({ checking, ok, message }: { checking: boolean; ok: boolean; message: string }) {
  return (
    <p role="status" className={cn("flex min-h-5 items-center gap-1.5 text-sm", checking ? "text-fg-muted" : ok ? "text-emerald-300" : "text-red-300")}>
      {checking ? <Loader2 className="size-4 animate-spin" /> : ok ? <CheckCircle2 className="size-4" /> : <XCircle className="size-4 shrink-0" />}
      {message}
    </p>
  );
}

export function OnboardingFlow({ me, initial, onFinished }: { me: Me; initial: Onboarding; onFinished: (tools: string[]) => void }) {
  const qc = useQueryClient();
  const save = useSaveOnboarding();
  const complete = useCompleteOnboarding();
  const profile = useUpdateProfile();
  const promo = usePromoCode();
  const logout = useLogout();
  const access = useAccess().data;

  const [step, setStep] = React.useState(() => Math.min(Math.max(initial.step, 1), TOTAL_STEPS));
  const [answers, setAnswers] = React.useState<OnboardingAnswers>(initial.answers);
  const [motion, setMotion] = React.useState<{ dir: 1 | -1; leaving: boolean }>({ dir: 1, leaving: false });
  const [typed, setTyped] = React.useState<string | null>(null);
  const [code, setCode] = React.useState("");
  const [terms, setTerms] = React.useState(!!initial.terms_accepted_at);

  const current = me.profile?.username ?? "";
  const username = typed ?? current;
  const changed = username !== current;
  const validFormat = USERNAME.test(username);
  const check = useUsernameAvailable(username, step === 6 && changed && validFormat);
  const usernameOk = validFormat && (!changed || (check.settled && !!check.data?.available));

  const heading = React.useRef<HTMLHeadingElement>(null);
  const moved = React.useRef(false);
  React.useEffect(() => {
    if (!moved.current) return;
    heading.current?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }, [step]);

  // Rascunho: grava pouco depois de cada resposta, para retomar mesmo que a página seja fechada antes do "Continuar".
  const draft = React.useRef<ReturnType<typeof setTimeout> | null>(null);
  const cancelDraft = () => {
    if (draft.current) clearTimeout(draft.current);
    draft.current = null;
  };
  React.useEffect(() => cancelDraft, []);
  const answer = (patch: Partial<OnboardingAnswers>) => {
    const next = { ...answers, ...patch };
    setAnswers(next);
    cancelDraft();
    draft.current = setTimeout(() => save.mutate({ answers: next }), 500);
  };

  const go = (to: number, dir: 1 | -1) => {
    moved.current = true;
    setMotion({ dir, leaving: true });
    setTimeout(() => {
      setStep(to);
      setMotion({ dir, leaving: false });
    }, 140);
  };

  const advance = async (override?: Partial<OnboardingAnswers>) => {
    cancelDraft();
    const next = { ...answers, ...override };
    try {
      if (step === 6 && changed) await profile.mutateAsync({ username });
      if (step < TOTAL_STEPS) {
        await save.mutateAsync({ step: step + 1, answers: next });
        setAnswers(next);
        go(step + 1, 1);
        return;
      }
      await complete.mutateAsync(terms);
      onFinished(next.tools);
      qc.setQueryData<Me>(meKey, (m) => (m ? { ...m, onboarding_pending: false } : m));
    } catch {
      /* exibido via ErrorAlert */
    }
  };

  const back = () => {
    cancelDraft();
    save.mutate({ step: step - 1, answers });
    go(step - 1, -1);
  };

  const busy = motion.leaving || complete.isPending || profile.isPending || save.isPending;
  const ready = step === 6 ? usernameOk : step === TOTAL_STEPS ? terms : canContinue(step, answers);
  const error = complete.error ?? profile.error ?? save.error;
  const [title, subtitle] = HEADINGS[step - 1];

  return (
    <div className="flex min-h-dvh flex-col lg:flex-row">
      <VisualPanel step={step} />
      <form
        noValidate
        className="flex min-w-0 flex-1 flex-col"
        onSubmit={(e) => {
          e.preventDefault();
          if (ready && !busy) void advance();
        }}
      >
        <header className="sticky top-0 z-10 bg-bg/90 backdrop-blur">
          <div className="mx-auto flex w-full max-w-3xl items-center gap-4 px-5 py-4 lg:py-7">
            <Progress step={step} />
            <button type="button" onClick={() => logout.mutate()} className="flex min-h-9 items-center gap-1.5 rounded-lg px-2 text-xs text-fg-muted transition-colors hover:text-fg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand">
              <LogOut className="size-3.5" /> Sair
            </button>
          </div>
        </header>

        <main className="flex flex-1 flex-col justify-center px-5 py-6 lg:py-8">
          <div
            key={step}
            data-leaving={motion.leaving || undefined}
            style={{ "--onb-x": `${motion.dir * 24}px` } as React.CSSProperties}
            className={cn("onboarding-step mx-auto w-full", step === 3 ? "max-w-4xl" : step >= 6 ? "max-w-md" : "max-w-3xl")}
          >
            <h1 ref={heading} tabIndex={-1} className="text-balance text-center text-[26px] font-semibold leading-tight tracking-[-0.025em] outline-none sm:text-4xl">{title}</h1>
            <p className="mx-auto mb-8 mt-3 max-w-lg text-center text-[15px] text-fg-muted lg:mb-10">{subtitle}</p>

            {step === 1 && <Choices name="usage" label={title} look="large" options={USAGE} value={answers.usage} onSelect={(v) => answer({ usage: v })} />}
            {step === 2 && <Choices name="goals" label={title} look="row" multiple options={GOALS} value={answers.goals} onSelect={(v) => answer({ goals: toggle(answers.goals, v) })} />}
            {step === 3 && (
              <>
                <Choices name="tools" label={title} look="art" multiple options={TOOLS} value={answers.tools} onSelect={(v) => answer({ tools: toggle(answers.tools, v) })} />
                {access?.enforced && <p className="mt-5 text-center text-xs text-fg-muted">Algumas ferramentas fazem parte dos planos pagos.</p>}
              </>
            )}
            {step === 4 && (
              <>
                <Choices name="source" label={title} look="chip" options={SOURCES} value={answers.source}
                  onSelect={(v) => answer({ source: v, source_other: v === "outro" ? answers.source_other : null })} />
                {answers.source === "outro" && (
                  <div className="mx-auto mt-6 flex max-w-sm animate-fade-up flex-col gap-2">
                    <Label htmlFor="source_other">Onde você conheceu o CLIPIA?</Label>
                    <Input id="source_other" autoFocus maxLength={80} value={answers.source_other ?? ""} onChange={(e) => answer({ source_other: e.target.value })} />
                  </div>
                )}
              </>
            )}
            {step === 5 && <Choices name="difficulty" label={title} look="row" options={DIFFICULTIES} value={answers.difficulty} onSelect={(v) => answer({ difficulty: v })} />}

            {step === 6 && (
              <div className="flex flex-col items-center gap-7">
                <UserAvatar name={me.profile?.name ?? ""} url={me.profile?.avatar_url ?? null} className="size-24 text-2xl ring-1 ring-line" />
                <div className="flex w-full flex-col gap-2">
                  <Label htmlFor="username">Nome de usuário</Label>
                  <div className={cn("flex items-center rounded-xl border bg-card focus-within:ring-2 focus-within:ring-brand/50", username && !validFormat ? "border-red-500/60" : "border-line")}>
                    <span className="pl-4 text-fg-muted">@</span>
                    <Input id="username" autoComplete="off" autoCapitalize="none" spellCheck={false} maxLength={30} value={username} aria-invalid={!usernameOk}
                      onChange={(e) => setTyped(e.target.value.toLowerCase())} className="h-13 border-0 bg-transparent pl-1 text-base focus-visible:ring-0" />
                  </div>
                  {!validFormat ? (
                    <UsernameStatus checking={!current && typed === null} ok={false} message={!current && typed === null ? "Preparando sua sugestão…" : "Use de 3 a 30 caracteres: letras minúsculas, números, _ ou ."} />
                  ) : !changed ? (
                    <UsernameStatus checking={false} ok message="Este nome já está reservado para você" />
                  ) : check.error ? (
                    <UsernameStatus checking={false} ok={false} message="Não foi possível verificar agora. Tente novamente." />
                  ) : !check.settled ? (
                    <UsernameStatus checking ok={false} message="Verificando disponibilidade…" />
                  ) : (
                    <UsernameStatus checking={false} ok={!!check.data?.available} message={check.data?.available ? "Nome disponível" : (check.data?.detail ?? "Nome indisponível")} />
                  )}
                </div>
              </div>
            )}

            {step === 7 && (
              <div className="flex flex-col gap-7">
                <div className="flex flex-col gap-2">
                  <Label htmlFor="promo">Você possui um código promocional? <span className="font-normal text-fg-muted">(opcional)</span></Label>
                  <div className="flex flex-col gap-2 sm:flex-row">
                    <Input id="promo" autoComplete="off" maxLength={60} placeholder="Digite seu código promocional" value={code}
                      onChange={(e) => { setCode(e.target.value); promo.reset(); }}
                      onKeyDown={(e) => {
                        if (e.key !== "Enter") return;
                        e.preventDefault();
                        if (code.trim()) promo.mutate(code.trim());
                      }} />
                    <Button type="button" variant="outline" className="h-11" disabled={!code.trim()} loading={promo.isPending} onClick={() => promo.mutate(code.trim())}>Aplicar código</Button>
                  </div>
                  {promo.error && <p role="alert" className="text-sm text-red-300">{promo.error.message}</p>}
                </div>
                <label className={cn("flex items-start gap-3 rounded-2xl border border-line bg-card p-4 text-sm", !initial.terms_accepted_at && "cursor-pointer")}>
                  <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-brand" checked={terms} disabled={!!initial.terms_accepted_at} onChange={(e) => setTerms(e.target.checked)} />
                  <span>
                    Li e aceito os <Link href="/termos" target="_blank" className="text-brand underline underline-offset-2">Termos de Uso</Link> e a{" "}
                    <Link href="/privacidade" target="_blank" className="text-brand underline underline-offset-2">Política de Privacidade</Link> do CLIPIA.
                    {initial.terms_accepted_at && <span className="mt-1 block text-xs text-fg-muted">Aceito no seu cadastro, em {formatDate(initial.terms_accepted_at)}.</span>}
                  </span>
                </label>
              </div>
            )}
            {error && <div className="mt-6"><ErrorAlert error={error} /></div>}
          </div>
        </main>

        <footer className="sticky bottom-0 z-10 border-t border-line-soft bg-bg/95 pb-[env(safe-area-inset-bottom)] backdrop-blur">
          <div className="mx-auto flex w-full max-w-3xl items-center gap-3 px-5 py-4">
            {step > 1 && <Button type="button" variant="ghost" size="lg" className="px-4" disabled={busy} onClick={back}><ArrowLeft /> Voltar</Button>}
            {step === 4 && <Button type="button" variant="ghost" size="lg" className="ml-auto px-4" disabled={busy} onClick={() => void advance({ source: null, source_other: null })}>Pular</Button>}
            <Button type="submit" size="lg" disabled={!ready || motion.leaving} loading={busy && !motion.leaving}
              className={cn("flex-1 sm:min-w-44 sm:flex-none", step !== 4 && "sm:ml-auto")}>
              {step === TOTAL_STEPS ? "Concluir configuração" : "Continuar"}
            </Button>
          </div>
        </footer>
      </form>
    </div>
  );
}
