"use client";
import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Onboarding, OnboardingAnswers } from "@/lib/onboarding";

const key = ["onboarding"] as const;

export function useOnboarding(enabled = true) {
  return useQuery({ queryKey: key, queryFn: () => api<Onboarding>("/users/me/onboarding"), enabled });
}

export function useSaveOnboarding() {
  const qc = useQueryClient();
  return useMutation({
    scope: { id: "onboarding" }, // gravações em fila: a última resposta sempre prevalece
    mutationFn: (body: { step?: number; answers?: Partial<OnboardingAnswers> }) =>
      api<Onboarding>("/users/me/onboarding", { method: "PATCH", body }),
    onSuccess: (data) => qc.setQueryData(key, data),
  });
}

export function useCompleteOnboarding() {
  return useMutation({
    scope: { id: "onboarding" },
    mutationFn: (accept_terms: boolean) => api<Onboarding>("/users/me/onboarding/complete", { method: "POST", body: { accept_terms } }),
  });
}

export function usePromoCode() {
  return useMutation({ mutationFn: (code: string) => api<void>("/users/me/onboarding/promo", { method: "POST", body: { code } }) });
}

/** Disponibilidade do nome de usuário (mesma regra da gravação), consultada após uma pausa na digitação. */
export function useUsernameAvailable(username: string, enabled: boolean) {
  const [debounced, setDebounced] = React.useState(username);
  React.useEffect(() => {
    const t = setTimeout(() => setDebounced(username), 400);
    return () => clearTimeout(t);
  }, [username]);
  const q = useQuery({
    queryKey: ["username-available", debounced],
    queryFn: () => api<{ available: boolean; detail: string | null }>("/users/me/username-available", { query: { username: debounced } }),
    enabled: enabled && debounced === username,
    staleTime: 5_000,
  });
  return { ...q, settled: debounced === username && !!q.data && !q.isFetching };
}
