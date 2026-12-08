"use client";
import * as React from "react";
import * as ProgressPrimitive from "@radix-ui/react-progress";
import { cn } from "@/lib/utils";

export function Progress({ value = 0, className }: { value?: number; className?: string }) {
  const v = Math.max(0, Math.min(100, value));
  return (
    <ProgressPrimitive.Root value={v} className={cn("relative h-2 w-full overflow-hidden rounded-full bg-line", className)}>
      <ProgressPrimitive.Indicator
        className="h-full bg-gradient-to-r from-brand to-brand-2 transition-all duration-700 ease-[var(--ease-out-soft)]"
        style={{ width: `${v}%` }}
      />
    </ProgressPrimitive.Root>
  );
}
