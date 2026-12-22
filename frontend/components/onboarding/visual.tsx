"use client";
import * as React from "react";
import { Art, type ArtVariant } from "@/components/landing/art";
import { Logo } from "@/components/logo";

/** Sequência visual de cada etapa (artes da marca, sem produções fictícias de usuários). */
const SCENES: ArtVariant[][] = [
  ["environment", "robot"],
  ["creative", "character"],
  ["robot", "fantasy"],
  ["city", "creative"],
  ["creature", "environment"],
  ["character", "creature"],
  ["fantasy", "city"],
];

export function OnboardingVisual({ step }: { step: number }) {
  const [tick, setTick] = React.useState(0);
  React.useEffect(() => {
    const t = setInterval(() => setTick((n) => n + 1), 7000);
    return () => clearInterval(t);
  }, []);
  const list = SCENES[(step - 1) % SCENES.length];
  const scene = list[tick % list.length];
  const [layers, setLayers] = React.useState<{ prev: ArtVariant | null; current: ArtVariant }>({ prev: null, current: scene });
  if (layers.current !== scene) setLayers({ prev: layers.current, current: scene });

  return (
    <div aria-hidden className="relative h-full w-full overflow-hidden rounded-[18px] bg-bg2 ring-1 ring-line-soft">
      {layers.prev && (
        <div key={layers.prev} className="absolute inset-0">
          <Art variant={layers.prev} />
        </div>
      )}
      <div key={layers.current} className="onboarding-scene absolute inset-0">
        <Art variant={layers.current} />
      </div>
      <div className="absolute inset-0 bg-gradient-to-t from-bg via-transparent to-bg/60" />
      <p className="absolute inset-x-8 bottom-8 hidden max-w-xs text-[26px] font-semibold leading-tight tracking-tight text-fg lg:block">
        Da ideia ao vídeo, com inteligência artificial.
      </p>
    </div>
  );
}

export function VisualPanel({ step }: { step: number }) {
  return (
    <aside className="relative h-32 shrink-0 p-3 sm:h-44 lg:sticky lg:top-0 lg:h-dvh lg:w-2/5 lg:p-4">
      <OnboardingVisual step={step} />
      <Logo href="/" className="absolute left-7 top-7 lg:left-10 lg:top-10" />
    </aside>
  );
}
