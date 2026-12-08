"use client";
import * as React from "react";
import { cn } from "@/lib/utils";

/** Paleta validada (escuro, superfície #171522): violeta = série principal / ganhos; laranja = perdas. */
export const C_MAIN = "#8b5cf6";
export const C_ALT = "#ea7a2a";

type Pt = { key: string; label: string; value: number | null };

function niceMax(v: number) {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}

function Tip({ x, children }: { x: number; children: React.ReactNode }) {
  return (
    <div className="pointer-events-none absolute -top-2 z-10 -translate-y-full whitespace-nowrap rounded-lg border border-line bg-bg2 px-2 py-1 text-xs shadow-lg"
      style={{ left: `${x}%`, transform: `translate(${x > 70 ? "-100%" : x < 30 ? "0" : "-50%"}, -100%)` }}>
      {children}
    </div>
  );
}

/** Linha com área; dias sem dado (fora da janela sincronizada) ficam como lacuna, nunca interpolados. */
export function LineChart({ points, format, height = 180, yLabel }: { points: Pt[]; format: (v: number) => string; height?: number; yLabel?: string }) {
  const [hover, setHover] = React.useState<number | null>(null);
  const ref = React.useRef<HTMLDivElement>(null);
  const vals = points.map((p) => p.value ?? 0);
  const max = niceMax(Math.max(...vals, 0));
  const W = 1000;
  const H = 100;
  const x = (i: number) => (points.length <= 1 ? W / 2 : (i / (points.length - 1)) * W);
  const y = (v: number) => H - (v / max) * H;
  const segs: string[] = [];
  let cur = "";
  points.forEach((p, i) => {
    if (p.value === null) { if (cur) segs.push(cur); cur = ""; return; }
    cur += `${cur ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`;
  });
  if (cur) segs.push(cur);
  const onMove = (e: React.MouseEvent) => {
    const r = ref.current?.getBoundingClientRect();
    if (!r || !points.length) return;
    const i = Math.round(((e.clientX - r.left) / r.width) * (points.length - 1));
    setHover(Math.max(0, Math.min(points.length - 1, i)));
  };
  const hp = hover !== null ? points[hover] : null;
  return (
    <div>
      <div className="relative pl-12" style={{ height }}>
        {[max, max / 2].filter((v, i) => i === 0 || format(v) !== format(max)).map((v) => (
          <div key={v} className="absolute inset-x-0 border-t border-line/50" style={{ top: `${(1 - v / max) * 100}%` }}>
            <span className="absolute -top-2 left-0 w-11 truncate text-right text-[10px] text-fg-muted">{format(v)}</span>
          </div>
        ))}
        <div className="absolute inset-x-0 bottom-0 border-t border-line" />
        <div ref={ref} className="relative h-full" onMouseMove={onMove} onMouseLeave={() => setHover(null)} role="img" aria-label={yLabel}>
          <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="h-full w-full overflow-visible">
            {segs.map((d, i) => {
              const xs = d.slice(1).split("L").map((s) => s.split(","));
              const area = `${d}L${xs[xs.length - 1][0]},${H}L${xs[0][0]},${H}Z`;
              return (
                <g key={i}>
                  <path d={area} fill={C_MAIN} opacity={0.15} />
                  <path d={d} fill="none" stroke={C_MAIN} strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
                </g>
              );
            })}
            {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={0} y2={H} stroke="currentColor" className="text-fg-muted" strokeWidth={1} vectorEffect="non-scaling-stroke" strokeDasharray="3 3" />}
          </svg>
          {hp && hp.value !== null && (
            <span className="pointer-events-none absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-card"
              style={{ left: `${(x(hover!) / W) * 100}%`, top: `${(y(hp.value) / H) * 100}%`, background: C_MAIN }} />
          )}
          {hp && <Tip x={(x(hover!) / W) * 100}><span className="text-fg-muted">{hp.label}: </span><b>{hp.value === null ? "sem dados" : format(hp.value)}</b></Tip>}
        </div>
      </div>
      {points.length > 0 && (
        <div className="mt-1.5 flex justify-between pl-12 text-[10px] text-fg-muted"><span>{points[0].label}</span><span>{points[points.length - 1].label}</span></div>
      )}
    </div>
  );
}

/** Barras divergentes: ganhos acima (violeta), perdas abaixo (laranja). */
export function DivergingBars({ items, height = 160 }: { items: { key: string; label: string; up: number | null; down: number | null }[]; height?: number }) {
  const [hover, setHover] = React.useState<number | null>(null);
  const max = niceMax(Math.max(...items.map((i) => Math.max(i.up ?? 0, i.down ?? 0)), 0));
  const hp = hover !== null ? items[hover] : null;
  return (
    <div>
      <div className="mb-2 flex gap-4 text-xs text-fg-muted">
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: C_MAIN }} />Ganhos</span>
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: C_ALT }} />Perdas</span>
      </div>
      <div className="relative pl-12" style={{ height }}>
        <span className="absolute left-0 top-0 w-11 text-right text-[10px] text-fg-muted">+{max}</span>
        <span className="absolute bottom-0 left-0 w-11 text-right text-[10px] text-fg-muted">−{max}</span>
        <div className="absolute inset-x-0 left-12 top-1/2 border-t border-line" />
        <div className="relative flex h-full gap-px" onMouseLeave={() => setHover(null)}>
          {items.map((it, i) => (
            <button key={it.key} type="button" className="relative flex h-full flex-1 flex-col focus:outline-none" aria-label={`${it.label}: +${it.up ?? 0} / −${it.down ?? 0}`}
              onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)}>
              <span className="flex flex-1 items-end"><span className={cn("block w-full rounded-t-[3px]", hover !== null && hover !== i && "opacity-50")}
                style={{ height: `${((it.up ?? 0) / max) * 100}%`, background: C_MAIN }} /></span>
              <span className="flex flex-1 items-start"><span className={cn("block w-full rounded-b-[3px]", hover !== null && hover !== i && "opacity-50")}
                style={{ height: `${((it.down ?? 0) / max) * 100}%`, background: C_ALT }} /></span>
            </button>
          ))}
        </div>
        {hp && <Tip x={((hover! + 0.5) / items.length) * 100}><span className="text-fg-muted">{hp.label}: </span>
          {hp.up === null ? "sem dados" : <><b>+{hp.up}</b> / <b>−{hp.down}</b> (saldo {(hp.up ?? 0) - (hp.down ?? 0)})</>}</Tip>}
      </div>
      {items.length > 0 && <div className="mt-1.5 flex justify-between pl-12 text-[10px] text-fg-muted"><span>{items[0].label}</span><span>{items[items.length - 1].label}</span></div>}
    </div>
  );
}

/** Barras verticais; `part` destaca a parcela de um subconjunto (ex.: enviados pela CLIPIA). */
export function Bars({ items, format, height = 160, partLabel, totalLabel }: {
  items: { key: string; label: string; value: number; part?: number }[]; format: (v: number) => string; height?: number; partLabel?: string; totalLabel?: string;
}) {
  const [hover, setHover] = React.useState<number | null>(null);
  const max = niceMax(Math.max(...items.map((i) => i.value), 0));
  const hp = hover !== null ? items[hover] : null;
  return (
    <div>
      {partLabel && (
        <div className="mb-2 flex gap-4 text-xs text-fg-muted">
          <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: C_MAIN, opacity: 0.45 }} />{totalLabel}</span>
          <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: C_MAIN }} />{partLabel}</span>
        </div>
      )}
      <div className="relative pl-12" style={{ height }}>
        {[max, max / 2].filter((v, i) => i === 0 || format(v) !== format(max)).map((v) => (
          <div key={v} className="absolute inset-x-0 border-t border-line/50" style={{ top: `${(1 - v / max) * 100}%` }}>
            <span className="absolute -top-2 left-0 w-11 truncate text-right text-[10px] text-fg-muted">{format(v)}</span>
          </div>
        ))}
        <div className="absolute inset-x-0 bottom-0 border-t border-line" />
        <div className="relative flex h-full items-end gap-[2px]" onMouseLeave={() => setHover(null)}>
          {items.map((it, i) => (
            <button key={it.key} type="button" className="relative flex h-full flex-1 flex-col justify-end focus:outline-none" aria-label={`${it.label}: ${format(it.value)}`}
              onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)}>
              <span className={cn("flex w-full flex-col justify-end overflow-hidden rounded-t-[4px]", hover !== null && hover !== i && "opacity-50")}
                style={{ height: `${Math.max((it.value / max) * 100, it.value > 0 ? 2 : 0)}%`, background: partLabel ? `color-mix(in oklab, ${C_MAIN} 45%, transparent)` : C_MAIN }}>
                {partLabel && it.part ? <span className="block w-full" style={{ height: `${(it.part / it.value) * 100}%`, background: C_MAIN }} /> : null}
              </span>
            </button>
          ))}
        </div>
        {hp && <Tip x={((hover! + 0.5) / items.length) * 100}><span className="text-fg-muted">{hp.label}: </span><b>{format(hp.value)}</b>
          {partLabel && <span className="text-fg-muted"> · {partLabel}: {hp.part ?? 0}</span>}</Tip>}
      </div>
      {items.length > 0 && <div className="mt-1.5 flex justify-between pl-12 text-[10px] text-fg-muted"><span>{items[0].label}</span><span>{items[items.length - 1].label}</span></div>}
    </div>
  );
}

/** Barras horizontais para comparar vídeos (valor rotulado em texto, não na cor). */
export function HBars({ items, format, selected, onSelect }: {
  items: { key: string; label: string; value: number }[]; format: (v: number) => string; selected?: string | null; onSelect?: (k: string) => void;
}) {
  const max = Math.max(...items.map((i) => i.value), 1);
  return (
    <ul className="space-y-2">
      {items.map((it) => (
        <li key={it.key}>
          <button type="button" onClick={() => onSelect?.(it.key)} className={cn("w-full rounded-lg p-1.5 text-left transition-colors hover:bg-bg2", selected === it.key && "bg-bg2 ring-1 ring-brand/50")}>
            <div className="flex justify-between gap-3 text-xs"><span className="truncate">{it.label}</span><span className="shrink-0 font-medium tabular-nums">{format(it.value)}</span></div>
            <div className="mt-1 h-2 rounded-full bg-bg"><div className="h-2 rounded-full" style={{ width: `${(it.value / max) * 100}%`, background: C_MAIN }} /></div>
          </button>
        </li>
      ))}
    </ul>
  );
}
