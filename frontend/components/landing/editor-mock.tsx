import { Captions, Play, Scissors, Sparkles, Wand2 } from "lucide-react";

export function EditorMock() {
  return (
    <div className="relative mx-auto w-full max-w-5xl">
      <div className="absolute -inset-8 -z-10 rounded-[3rem] bg-gradient-to-r from-brand/30 via-brand-2/20 to-brand/30 blur-3xl" />
      <div className="overflow-hidden rounded-2xl border border-line bg-bg2 shadow-2xl shadow-brand/20">
        <div className="flex items-center gap-2 border-b border-line px-4 py-3">
          <span className="size-3 rounded-full bg-red-500/70" />
          <span className="size-3 rounded-full bg-amber-500/70" />
          <span className="size-3 rounded-full bg-emerald-500/70" />
          <span className="ml-3 text-xs text-fg-muted">Editor · Podcast episódio 42</span>
        </div>
        <div className="grid gap-4 p-4 md:grid-cols-[1fr_260px]">
          <div className="flex flex-col gap-4">
            <div className="relative flex aspect-video items-center justify-center overflow-hidden rounded-xl bg-gradient-to-br from-brand/40 via-card to-bg">
              <div className="absolute inset-0 bg-grid opacity-60" />
              <div className="relative flex aspect-[9/16] h-[85%] flex-col justify-end rounded-xl border border-white/10 bg-gradient-to-b from-brand-2/30 to-black/80 p-3 shadow-2xl">
                <p className="rounded-md bg-black/60 px-2 py-1 text-center text-xs font-bold uppercase tracking-wide text-white">
                  &quot;Isso mudou <span className="text-brand-light">tudo</span>&quot;
                </p>
              </div>
              <span className="absolute flex size-14 items-center justify-center rounded-full bg-white/10 backdrop-blur">
                <Play className="size-6 fill-white text-white" />
              </span>
            </div>
            <div className="space-y-2">
              <div className="flex h-10 gap-1 overflow-hidden rounded-lg">
                {[30, 14, 22, 8, 26].map((w, i) => (
                  <div key={i} style={{ width: `${w}%` }} className={i === 2 ? "rounded-md bg-gradient-to-r from-brand to-brand-2" : "rounded-md bg-line"} />
                ))}
              </div>
              <div className="flex h-6 items-end gap-0.5">
                {Array.from({ length: 60 }).map((_, i) => (
                  <div key={i} className="flex-1 rounded-sm bg-brand-light/30" style={{ height: `${20 + ((i * 37) % 80)}%` }} />
                ))}
              </div>
            </div>
          </div>
          <div className="hidden flex-col gap-2 md:flex">
            {[
              { icon: Sparkles, t: "Clip 1 · Score 94", s: "0:42 – 1:18" },
              { icon: Scissors, t: "Clip 2 · Score 88", s: "3:05 – 3:47" },
              { icon: Captions, t: "Clip 3 · Score 81", s: "7:12 – 7:55" },
              { icon: Wand2, t: "Clip 4 · Score 77", s: "11:30 – 12:02" },
            ].map((c, i) => (
              <div key={i} className={`flex items-center gap-3 rounded-xl border p-3 ${i === 0 ? "border-brand/60 bg-brand/10" : "border-line bg-card"}`}>
                <c.icon className="size-4 text-brand-light" />
                <div>
                  <p className="text-xs font-medium">{c.t}</p>
                  <p className="text-[11px] text-fg-muted">{c.s}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
