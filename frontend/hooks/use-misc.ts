"use client";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, uploadWithProgress } from "@/lib/api";
import type { Character, CharacterIn, NotificationCategory, NotificationPage, NotificationPrefs } from "@/lib/types";

export function useCharacters() {
  return useQuery({ queryKey: ["characters"], queryFn: () => api<Character[]>("/characters") });
}

export function useSaveCharacter() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id?: string; body: CharacterIn }) =>
      v.id
        ? api<Character>(`/characters/${v.id}`, { method: "PATCH", body: v.body })
        : api<Character>("/characters", { method: "POST", body: v.body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["characters"] }),
  });
}

export function useCharacterReference() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; file: File | null }) =>
      v.file
        ? uploadWithProgress<Character>(`/characters/${v.id}/reference`, v.file).promise
        : api<Character>(`/characters/${v.id}/reference`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["characters"] }),
  });
}

export function useDeleteCharacter() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/characters/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["characters"] }),
  });
}

/** Últimas notificações (sino). Com o tempo real conectado não há polling; sem ele, a cada 60 s. */
export function useNotifications(enabled = true, poll = true) {
  return useQuery({
    queryKey: ["notifications"],
    queryFn: () => api<NotificationPage>("/notifications"),
    enabled,
    refetchInterval: poll ? 60_000 : false,
  });
}

const PAGE = 20;

export function useNotificationList(filter: { unread: boolean; category: NotificationCategory | "" }) {
  return useInfiniteQuery({
    queryKey: ["notifications", "list", filter],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api<NotificationPage>("/notifications", {
        query: { limit: PAGE, offset: pageParam, unread_only: filter.unread || undefined, category: filter.category || undefined },
      }),
    getNextPageParam: (last, all) => {
      const loaded = all.reduce((n, p) => n + p.items.length, 0);
      return loaded < last.total ? loaded : undefined;
    },
  });
}

export function useNotificationPrefs() {
  return useQuery({ queryKey: ["notification-prefs"], queryFn: () => api<NotificationPrefs>("/notifications/preferences") });
}

export function useUpdateNotificationPrefs() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (prefs: Partial<Record<NotificationCategory, boolean>>) =>
      api<NotificationPrefs>("/notifications/preferences", { method: "PATCH", body: { prefs } }),
    onSuccess: (data) => qc.setQueryData(["notification-prefs"], data),
  });
}

export function useMarkNotification() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string | "all") =>
      id === "all"
        ? api<void>("/notifications/read-all", { method: "POST" })
        : api<void>(`/notifications/${id}/read`, { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notifications"] });
      qc.invalidateQueries({ queryKey: ["me"] });
    },
  });
}
