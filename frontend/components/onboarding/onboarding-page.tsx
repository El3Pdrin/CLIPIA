"use client";
import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { ErrorAlert } from "@/components/api-error";
import { safeNext } from "@/components/auth/login-form";
import { Finished } from "@/components/onboarding/finished";
import { OnboardingFlow } from "@/components/onboarding/flow";
import { Skeleton } from "@/components/ui/skeleton";
import { meKey, useMe } from "@/hooks/use-auth";
import { useOnboarding } from "@/hooks/use-onboarding";
import { ApiError } from "@/lib/api";

export function OnboardingPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const next = safeNext(useSearchParams()?.get("next") ?? null);
  const { data: me, error } = useMe();
  const onboarding = useOnboarding(!!me?.onboarding_pending);
  const [finished, setFinished] = React.useState<string[] | null>(null);

  const unauthorized = error instanceof ApiError && error.status === 401;
  const skip = !!me && !me.onboarding_pending && !finished;
  React.useEffect(() => {
    if (unauthorized) router.replace("/login");
    else if (skip) router.replace(next);
  }, [unauthorized, skip, next, router]);

  // O nome de usuário é gerado pelo /auth/me; a resposta do cadastro ainda vem sem ele.
  const missingUsername = !!me && !me.profile?.username;
  React.useEffect(() => {
    if (missingUsername) void qc.invalidateQueries({ queryKey: meKey });
  }, [missingUsername, qc]);

  if (finished) return <Finished tools={finished} onEnter={() => router.replace(next)} />;
  if (me?.onboarding_pending && onboarding.data) return <OnboardingFlow me={me} initial={onboarding.data} onFinished={setFinished} />;
  const failure = unauthorized ? null : (error ?? onboarding.error);
  return (
    <div className="flex min-h-dvh items-center justify-center p-6">
      {failure ? <ErrorAlert error={failure} /> : <Skeleton className="h-64 w-full max-w-xl rounded-2xl" />}
    </div>
  );
}
