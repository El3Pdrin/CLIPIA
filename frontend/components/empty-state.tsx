import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  className,
}: {
  icon: LucideIcon;
  title: string;
  description?: string;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-line bg-bg-alt px-6 py-14 text-center", className)}>
      <div className="flex size-14 items-center justify-center rounded-2xl border border-line bg-card-2 text-brand">
        <Icon className="size-6" />
      </div>
      <div>
        <p className="text-[17px] font-semibold tracking-tight">{title}</p>
        {description && <p className="mt-1 max-w-sm text-sm text-fg-muted">{description}</p>}
      </div>
      {action}
    </div>
  );
}
