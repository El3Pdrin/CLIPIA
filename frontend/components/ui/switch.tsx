"use client";
import { cn } from "@/lib/utils";

export function Switch({
  checked,
  onCheckedChange,
  disabled,
  label,
}: {
  checked: boolean;
  onCheckedChange: (v: boolean) => void;
  disabled?: boolean;
  label?: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onCheckedChange(!checked)}
      className={cn(
        "relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border border-line transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand/60 disabled:opacity-50",
        checked ? "border-brand bg-brand" : "bg-card-2",
      )}
    >
      <span className={cn("inline-block size-4 rounded-full shadow transition-transform", checked ? "translate-x-6 bg-on-brand" : "translate-x-1 bg-fg-muted")} />
    </button>
  );
}

/** Switch com rótulo visível (clicar no texto também alterna). */
export function SwitchField(props: { checked: boolean; onCheckedChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <label className="inline-flex cursor-pointer items-center gap-3 text-sm">
      <Switch {...props} />
      <span onClick={(e) => { e.preventDefault(); if (!props.disabled) props.onCheckedChange(!props.checked); }}>{props.label}</span>
    </label>
  );
}
