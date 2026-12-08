"use client";
import * as React from "react";
import { Play } from "lucide-react";
import { useRegisterView } from "@/hooks/use-community";
import type { Post } from "@/lib/types";
import { cn } from "@/lib/utils";

const MIN_SECONDS = 3;
const MIN_RATIO = 0.3;

/**
 * Player com carregamento progressivo (preload="none" + poster).
 * Conta só tempo realmente assistido (ignora saltos) e envia a visualização uma vez;
 * o backend reaplica as regras e deduplica.
 */
export function VideoPlayer({ post, className, autoFocus }: { post: Post; className?: string; autoFocus?: boolean }) {
  const ref = React.useRef<HTMLVideoElement>(null);
  const [started, setStarted] = React.useState(false);
  const watched = React.useRef(0);
  const last = React.useRef<number | null>(null);
  const sent = React.useRef(false);
  const view = useRegisterView();

  const onTime = () => {
    const v = ref.current;
    if (!v || sent.current) return;
    const t = v.currentTime;
    if (last.current !== null && !v.paused) {
      const delta = t - last.current;
      if (delta > 0 && delta < 1.5) watched.current += delta;
    }
    last.current = t;
    const dur = Number.isFinite(v.duration) ? v.duration : post.duration_seconds ?? 0;
    const required = dur > 0 ? Math.min(MIN_SECONDS, dur * MIN_RATIO) : MIN_SECONDS;
    if (watched.current >= required && !post.is_owner) {
      sent.current = true;
      view.mutate({ id: post.id, watched: Math.round(watched.current * 10) / 10 });
    }
  };

  if (!post.video_url) {
    return (
      <div className={cn("flex aspect-[9/16] max-h-[70vh] items-center justify-center bg-bg2 text-sm text-fg-muted", className)}>
        Vídeo indisponível
      </div>
    );
  }

  return (
    <div className={cn("relative overflow-hidden bg-black", className)}>
      <video
        ref={ref}
        src={post.video_url}
        poster={post.thumbnail_url ?? undefined}
        preload={autoFocus ? "metadata" : "none"}
        controls={started}
        playsInline
        className="mx-auto max-h-[70vh] w-full object-contain"
        onTimeUpdate={onTime}
        onSeeking={() => (last.current = null)}
        onPlay={() => setStarted(true)}
        aria-label={post.title}
      />
      {!started && (
        <button
          type="button"
          onClick={() => {
            setStarted(true);
            void ref.current?.play();
          }}
          className="group absolute inset-0 flex items-center justify-center bg-gradient-to-t from-black/60 via-transparent to-transparent"
          aria-label={`Reproduzir ${post.title}`}
        >
          <span className="flex size-16 items-center justify-center rounded-full bg-white/15 backdrop-blur transition-transform group-hover:scale-110">
            <Play className="size-7 fill-white text-white" />
          </span>
        </button>
      )}
      {post.is_mock && (
        <span className="absolute left-3 top-3 rounded-md bg-amber-500/90 px-2 py-0.5 text-[10px] font-semibold text-black">DEMO</span>
      )}
    </div>
  );
}
