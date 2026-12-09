"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { AuthOut, LoginIn, Me, ProfileUpdateIn, RegisterIn, SystemConfig } from "@/lib/types";

export const meKey = ["me"] as const;

export function useMe(enabled = true) {
  return useQuery({ queryKey: meKey, queryFn: () => api<Me>("/auth/me"), enabled, staleTime: 10_000 });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: LoginIn) => api<AuthOut>("/auth/login", { method: "POST", body }),
    onSuccess: (data) => qc.setQueryData(meKey, data.user),
  });
}

export function useRegister() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: RegisterIn) => api<AuthOut>("/auth/register", { method: "POST", body }),
    onSuccess: (data) => qc.setQueryData(meKey, data.user),
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<void>("/auth/logout", { method: "POST" }),
    onSettled: () => {
      qc.clear();
      if (typeof window !== "undefined") window.location.assign("/login");
    },
  });
}

export function useForgotPassword() {
  return useMutation({ mutationFn: (email: string) => api<void>("/auth/password/forgot", { method: "POST", body: { email } }) });
}

export function useResetPassword() {
  return useMutation({
    mutationFn: (body: { token: string; new_password: string }) => api<void>("/auth/password/reset", { method: "POST", body }),
  });
}

export function useVerifyEmail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (token: string) => api<{ credits_granted: number }>("/auth/email/verify", { method: "POST", body: { token } }),
    onSuccess: () => qc.invalidateQueries(),
  });
}

export function useResendEmail() {
  return useMutation({ mutationFn: () => api<{ detail: string }>("/auth/email/resend", { method: "POST" }) });
}

export function useUpdateProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ProfileUpdateIn) => api<Me>("/users/me", { method: "PATCH", body }),
    onSuccess: (me) => qc.setQueryData(meKey, me),
  });
}

export function useChangePassword() {
  return useMutation({
    mutationFn: (body: { current_password: string; new_password: string }) =>
      api<void>("/users/me/password", { method: "POST", body }),
  });
}

export function useSystemConfig() {
  return useQuery({ queryKey: ["system-config"], queryFn: () => api<SystemConfig>("/system/config"), staleTime: 60_000 });
}
