"use client";
import { Check } from "lucide-react";
import { Art } from "@/components/landing/art";
import type { Choice } from "@/lib/onboarding";
import { cn } from "@/lib/utils";

type Look = "large" | "row" | "art" | "chip";

const GRID: Record<Look, string> = {
  large: "grid gap-4 sm:grid-cols-2",
  row: "grid gap-3 sm:grid-cols-2",
  art: "grid gap-3 sm:grid-cols-2 xl:grid-cols-4 lg:gap-4",
  chip: "flex flex-wrap justify-center gap-2.5",
};

const CARD =
  "group relative cursor-pointer border border-line bg-card transition-[border-color,background-color,transform] duration-200 hover:border-[#3f3f3f] hover:bg-card-2 active:scale-[0.99] has-[:checked]:border-brand has-[:checked]:bg-[#1c2109] has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-brand/60";

function Mark({ round }: { round: boolean }) {
  return (
    <span
      aria-hidden
      className={cn(
        "flex size-5 shrink-0 items-center justify-center border border-[#4a4a4a] bg-black/40 text-transparent transition-colors group-has-[:checked]:border-brand group-has-[:checked]:bg-brand group-has-[:checked]:text-on-brand",
        round ? "rounded-full" : "rounded-md",
      )}
    >
      <Check className="size-3.5" strokeWidth={3} />
    </span>
  );
}

/** Opções em cards sobre inputs nativos (teclado e leitor de tela funcionam sem código extra). */
export function Choices({ name, label, options, value, multiple = false, look, onSelect }: {
  name: string;
  label: string;
  options: Choice[];
  value: string | null | string[];
  multiple?: boolean;
  look: Look;
  onSelect: (value: string) => void;
}) {
  const isOn = (v: string) => (Array.isArray(value) ? value.includes(v) : value === v);
  return (
    <div role={multiple ? "group" : "radiogroup"} aria-label={label} className={GRID[look]}>
      {options.map(({ value: v, label: title, desc, icon: Icon, art }) => {
        const input = (
          <input type={multiple ? "checkbox" : "radio"} name={name} value={v} checked={isOn(v)} onChange={() => onSelect(v)} className="sr-only" />
        );
        if (look === "chip") {
          return (
            <label key={v} className={cn(CARD, "flex min-h-11 items-center rounded-full px-5 text-sm font-medium text-fg-muted hover:text-fg has-[:checked]:text-brand")}>
              {input}
              {title}
            </label>
          );
        }
        if (look === "art") {
          return (
            <label key={v} className={cn(CARD, "flex overflow-hidden rounded-2xl sm:flex-col")}>
              {input}
              <span className="relative w-24 shrink-0 overflow-hidden sm:h-28 sm:w-full">
                {art && <Art variant={art} className="absolute inset-0 transition-transform duration-500 group-hover:scale-105" />}
              </span>
              <span className="flex-1 p-3.5 pr-10 sm:pr-3.5">
                <span className="block text-[15px] font-semibold leading-snug">{title}</span>
                <span className="mt-1 block text-[13px] leading-snug text-fg-muted">{desc}</span>
              </span>
              <span className="absolute right-3 top-3"><Mark round={!multiple} /></span>
            </label>
          );
        }
        return (
          <label key={v} className={cn(CARD, "flex rounded-2xl", look === "large" ? "min-h-40 flex-col p-6 sm:min-h-60" : "items-start gap-3.5 p-4")}>
            {input}
            {Icon && (
              <span className="flex size-10 shrink-0 items-center justify-center rounded-[10px] bg-card-2 text-fg-muted ring-1 ring-line transition-colors group-has-[:checked]:text-brand">
                <Icon className="size-5" />
              </span>
            )}
            <span className={cn("flex-1", look === "large" && "mt-auto flex-none pt-6")}>
              <span className={cn("block font-semibold leading-snug", look === "large" ? "text-lg" : "text-[15px]")}>{title}</span>
              <span className={cn("mt-1 block leading-snug text-fg-muted", look === "large" ? "text-sm" : "text-[13px]")}>{desc}</span>
            </span>
            <span className={look === "large" ? "absolute right-5 top-5" : undefined}><Mark round={!multiple} /></span>
          </label>
        );
      })}
    </div>
  );
}
