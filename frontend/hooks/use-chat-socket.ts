"use client";
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useRealtime } from "@/components/realtime-provider";
import type { ChatEvent } from "@/lib/types";
import { messagesKey, roomsKey, upsertMessage } from "./use-chat";

export type { SocketState } from "@/components/realtime-provider";

/**
 * Bate-papo sobre a conexão única do app: assina a sala atual, reassina e recarrega o histórico
 * após reconectar (sem perder mensagens).
 */
export function useChatSocket(roomId: string | undefined, handlers: {
  onPresence?: (roomId: string, count: number) => void;
  onTyping?: (roomId: string, user: { id: string; name: string }) => void;
  onIncoming?: (roomId: string, authorId: string) => void;
}) {
  const qc = useQueryClient();
  const { state, generation, send, subscribe } = useRealtime();
  const h = React.useRef(handlers);
  React.useEffect(() => {
    h.current = handlers;
  });

  React.useEffect(() => {
    let activityTimer: ReturnType<typeof setTimeout> | undefined;
    const off = subscribe((raw) => {
      const evt = raw as unknown as ChatEvent;
      switch (evt.type) {
        case "message.created":
          upsertMessage(qc, evt.message, true);
          h.current.onIncoming?.(evt.room_id, evt.message.author.id);
          break;
        case "message.updated":
        case "message.deleted":
        case "reaction.updated":
          upsertMessage(qc, evt.message, false);
          break;
        case "presence":
          h.current.onPresence?.(evt.room_id, evt.online_count);
          qc.setQueryData(roomsKey, (rs: { id: string; online_count: number }[] | undefined) =>
            rs?.map((r) => (r.id === evt.room_id ? { ...r, online_count: evt.online_count } : r)),
          );
          break;
        case "typing":
          h.current.onTyping?.(evt.room_id, evt.user);
          break;
        case "room.activity":
        case "room.updated":
          clearTimeout(activityTimer);
          activityTimer = setTimeout(() => qc.invalidateQueries({ queryKey: roomsKey }), 800);
          break;
      }
    });
    return () => {
      off();
      clearTimeout(activityTimer);
    };
  }, [qc, subscribe]);

  // Reconexão (generation > 1): recarrega histórico e salas para não perder mensagens.
  React.useEffect(() => {
    if (generation > 1) {
      qc.invalidateQueries({ queryKey: ["chat", "messages"] });
      qc.invalidateQueries({ queryKey: roomsKey });
    }
  }, [generation, qc]);

  React.useEffect(() => {
    if (!roomId || generation === 0) return;
    send({ type: "subscribe", room_id: roomId });
    return () => send({ type: "unsubscribe", room_id: roomId });
  }, [roomId, generation, send]);

  const typing = React.useCallback(() => roomId && send({ type: "typing", room_id: roomId }), [roomId, send]);
  return { state, typing, refetch: () => roomId && qc.invalidateQueries({ queryKey: messagesKey(roomId) }) };
}
