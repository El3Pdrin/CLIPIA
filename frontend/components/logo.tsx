import Link from "next/link";
import { Sparkles } from "lucide-react";
import { BRAND } from "@/lib/config";
import { cn } from "@/lib/utils";

export function Logo({ href = "/", className }: { href?: string; className?: string }) {
  return (
    <Link href={href} className={cn("flex items-center gap-2 font-semibold tracking-tight", className)}>
      <span className="flex size-8 items-center justify-center rounded-xl bg-gradient-to-br from-brand to-brand-2 shadow-lg shadow-brand/40">
        <Sparkles className="size-4 text-white" />
      </span>
      <span className="text-lg">{BRAND}</span>
    </Link>
  );
}
