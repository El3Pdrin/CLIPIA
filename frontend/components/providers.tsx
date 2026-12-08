"use client";
import * as React from "react";
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "@/components/ui/toast";
import { ApiError } from "@/lib/api";

function redirectOn401(err: unknown) {
  if (typeof window === "undefined") return;
  if (!(err instanceof ApiError) || err.status !== 401) return;
  const path = window.location.pathname;
  if (path.startsWith("/app") || path.startsWith("/admin")) {
    window.location.assign(`/login?next=${encodeURIComponent(path)}`);
  }
}

export function makeQueryClient() {
  return new QueryClient({
    queryCache: new QueryCache({ onError: redirectOn401 }),
    mutationCache: new MutationCache({ onError: redirectOn401 }),
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        refetchOnWindowFocus: false,
        retry: (count, err) => {
          if (err instanceof ApiError && err.status > 0 && err.status < 500) return false;
          if (err instanceof ApiError && err.status === 503) return false;
          return count < 2;
        },
      },
      mutations: { retry: false },
    },
  });
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = React.useState(makeQueryClient);
  return (
    <QueryClientProvider client={client}>
      {children}
      <Toaster />
    </QueryClientProvider>
  );
}
