"use client";
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "@/components/ui/toast";
import { meKey } from "@/hooks/use-auth";
import { config } from "@/lib/config";
import type { Me, Notification, NotificationPage } from "@/lib/types";

export type SocketState = "connecting" | "open" | "reconnecting" | "offline";
type Listener = (evt: { type: string } & Record<string, unknown>) => void;

interface RealtimeValue {
  state: SocketState;
  /** Incrementa a cada (re)conexão aberta: use para reassinar salas e recarregar dados. */
  generation: number;
  send: (data: object) => void;
  subscribe: (fn: Listener) => () => void;
}

const RealtimeContext = React.createContext<RealtimeValue | null>(null);

function wsUrl() {
  const u = new URL(config.apiUrl);
  u.protocol = u.protocol === "https:" ? "wss:" : "ws:";
  u.pathname = `${u.pathname.replace(/\/$/, "")}/chat/ws`;
  return u.toString();
}

/**
 * Conexão WebSocket única do app (bate-papo + notificações): backoff exponencial, heartbeat
 * e reconexão automática. Notificações chegam só depois de gravadas no banco.
 */
export function RealtimeProvider({ children }: { children: React.ReactNode }) {
  const qc = useQueryClient();
  const [state, setState] = React.useState<SocketState>("connecting");
  const [generation, setGeneration] = React.useState(0);
  const ws = React.useRef<WebSocket | null>(null);
  const listeners = React.useRef(new Set<Listener>());

  const send = React.useCallback((data: object) => {
    if (ws.current?.readyState === WebSocket.OPEN) ws.current.send(JSON.stringify(data));
  }, []);
  const subscribe = React.useCallback((fn: Listener) => {
    listeners.current.add(fn);
    return () => {
      listeners.current.delete(fn);
    };
  }, []);

  React.useEffect(() => {
    let attempt = 0;
    let stopped = false;
    let hadConnection = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let beat: ReturnType<typeof setInterval> | undefined;

    const onNotification = (n: Notification) => {
      let added = false;
      qc.setQueryData<NotificationPage>(["notifications"], (page) => {
        if (!page || page.items.some((i) => i.id === n.id)) return page;
        added = true;
        return { ...page, items: [n, ...page.items].slice(0, 30), total: page.total + 1, unread: page.unread + 1 };
      });
      if (!added) qc.invalidateQueries({ queryKey: ["notifications"], exact: true });
      qc.invalidateQueries({ queryKey: ["notifications", "list"] });
      qc.setQueryData<Me>(meKey, (me) => (me ? { ...me, unread_notifications: me.unread_notifications + 1 } : me));
      toast.info(n.title, n.body || undefined);
    };

    const connect = () => {
      if (stopped) return;
      if (!navigator.onLine) {
        setState("offline");
        return;
      }
      setState(hadConnection ? "reconnecting" : "connecting");
      const sock = new WebSocket(wsUrl());
      ws.current = sock;
      sock.onopen = () => {
        attempt = 0;
        setState("open");
        if (hadConnection) qc.invalidateQueries({ queryKey: ["notifications"] });
        hadConnection = true;
        setGeneration((g) => g + 1);
        beat = setInterval(() => sock.readyState === WebSocket.OPEN && sock.send(JSON.stringify({ type: "ping", t: Date.now() })), 25_000);
      };
      sock.onmessage = (e) => {
        let evt: { type: string } & Record<string, unknown>;
        try {
          evt = JSON.parse(e.data);
        } catch {
          return;
        }
        if (evt.type === "notification.created") onNotification(evt.notification as Notification);
        else if (evt.type === "notifications.refresh") {
          qc.invalidateQueries({ queryKey: ["notifications"] });
          qc.invalidateQueries({ queryKey: meKey });
        }
        listeners.current.forEach((fn) => fn(evt));
      };
      sock.onclose = (e) => {
        clearInterval(beat);
        if (stopped) return;
        if (e.code === 4401) {
          setState("offline");
          return;
        }
        setState(navigator.onLine ? "reconnecting" : "offline");
        const delay = Math.min(30_000, 1000 * 2 ** attempt) + Math.random() * 500;
        attempt += 1;
        retry = setTimeout(connect, delay);
      };
      sock.onerror = () => sock.close();
    };

    const online = () => {
      clearTimeout(retry);
      if (ws.current?.readyState !== WebSocket.OPEN) connect();
    };
    const offline = () => setState("offline");
    window.addEventListener("online", online);
    window.addEventListener("offline", offline);
    connect();
    return () => {
      stopped = true;
      clearTimeout(retry);
      clearInterval(beat);
      window.removeEventListener("online", online);
      window.removeEventListener("offline", offline);
      ws.current?.close();
    };
  }, [qc]);

  const value = React.useMemo(() => ({ state, generation, send, subscribe }), [state, generation, send, subscribe]);
  return <RealtimeContext.Provider value={value}>{children}</RealtimeContext.Provider>;
}

export function useRealtime() {
  const ctx = React.useContext(RealtimeContext);
  if (!ctx) throw new Error("useRealtime precisa estar dentro de RealtimeProvider");
  return ctx;
}
