"use client";
import { useInfiniteQuery, useMutation, useQuery, useQueryClient, type InfiniteData, type QueryClient } from "@tanstack/react-query";
import { api, uploadWithProgress } from "@/lib/api";
import type { ChatAttachment, ChatConfig, ChatMessage, ChatPage, ChatRoom } from "@/lib/types";

export const roomsKey = ["chat", "rooms"] as const;
export const messagesKey = (roomId: string) => ["chat", "messages", roomId] as const;

export function useChatConfig() {
  return useQuery({ queryKey: ["chat", "config"], queryFn: () => api<ChatConfig>("/chat/config"), staleTime: Infinity });
}

export function useRooms() {
  return useQuery({ queryKey: roomsKey, queryFn: () => api<ChatRoom[]>("/chat/rooms"), refetchInterval: 120_000 });
}

export function useMessages(roomId: string | undefined) {
  return useInfiniteQuery({
    queryKey: messagesKey(roomId ?? ""),
    queryFn: ({ pageParam }) => api<ChatPage>(`/chat/rooms/${roomId}/messages`, { query: { before: pageParam, limit: 50 } }),
    initialPageParam: undefined as string | undefined,
    // pages[0] = mais recentes; próxima página = mensagens anteriores à mais antiga carregada
    getNextPageParam: (last) => (last.has_more && last.items.length ? last.items[0].id : undefined),
    enabled: !!roomId,
    staleTime: Infinity,
  });
}

/** Insere/atualiza uma mensagem no cache sem refetch (dedupe por id). */
export function upsertMessage(qc: QueryClient, msg: ChatMessage, insert: boolean) {
  qc.setQueryData<InfiniteData<ChatPage>>(messagesKey(msg.room_id), (d) => {
    if (!d) return d;
    let found = false;
    const pages = d.pages.map((p) => ({
      ...p,
      items: p.items.map((m) => {
        if (m.id !== msg.id) return m;
        found = true;
        return msg;
      }),
    }));
    if (!found && insert && pages.length) pages[0] = { ...pages[0], items: [...pages[0].items, msg] };
    return { ...d, pages };
  });
}

export function useOnline(roomId: string | undefined, version: number) {
  return useQuery({
    queryKey: ["chat", "online", roomId, version],
    queryFn: () => api<{ items: ChatMessage["author"][] }>(`/chat/rooms/${roomId}/online`),
    enabled: !!roomId,
    placeholderData: (prev) => prev,
  });
}

export function useSendMessage(roomId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { body: string; reply_to_id?: string | null; attachment_ids?: string[] }) =>
      api<ChatMessage>(`/chat/rooms/${roomId}/messages`, { method: "POST", body }),
    onSuccess: (m) => upsertMessage(qc, m, true),
  });
}

export function useMessageAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (a: { id: string; action: "edit" | "delete" | "react"; body?: string; emoji?: string }) =>
      a.action === "edit"
        ? api<ChatMessage>(`/chat/messages/${a.id}`, { method: "PATCH", body: { body: a.body } })
        : a.action === "delete"
          ? api<ChatMessage>(`/chat/messages/${a.id}`, { method: "DELETE" })
          : api<ChatMessage>(`/chat/messages/${a.id}/reactions`, { method: "POST", body: { emoji: a.emoji } }),
    onSuccess: (m) => upsertMessage(qc, m, false),
  });
}

export function useReportMessage() {
  return useMutation({
    mutationFn: (v: { id: string; reason: string; details?: string }) =>
      api<void>(`/chat/messages/${v.id}/report`, { method: "POST", body: { reason: v.reason, details: v.details } }),
  });
}

export function useMarkRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (roomId: string) => api<void>(`/chat/rooms/${roomId}/read`, { method: "POST" }),
    onSuccess: (_r, roomId) =>
      qc.setQueryData<ChatRoom[]>(roomsKey, (rs) => rs?.map((r) => (r.id === roomId ? { ...r, unread_count: 0, is_member: true } : r))),
  });
}

export function uploadAttachment(roomId: string, file: File, onProgress?: (p: number) => void) {
  return uploadWithProgress<ChatAttachment>(`/chat/rooms/${roomId}/attachments`, file, onProgress);
}

export function useBlocks() {
  return useQuery({ queryKey: ["chat", "blocks"], queryFn: () => api<{ items: { id: string; name: string }[] }>("/chat/blocks") });
}

export function useToggleBlock() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { userId: string; on: boolean }) => api<void>(`/chat/blocks/${v.userId}`, { method: v.on ? "POST" : "DELETE" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["chat", "blocks"] });
      qc.invalidateQueries({ queryKey: roomsKey });
    },
  });
}

export function useRoomAdmin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id?: string; remove?: boolean; data?: Record<string, unknown> }) =>
      v.remove
        ? api<void>(`/chat/rooms/${v.id}`, { method: "DELETE" })
        : v.id
          ? api(`/chat/rooms/${v.id}`, { method: "PATCH", body: v.data })
          : api<{ id: string; slug: string }>("/chat/rooms", { method: "POST", body: v.data }),
    onSuccess: () => qc.invalidateQueries({ queryKey: roomsKey }),
  });
}
