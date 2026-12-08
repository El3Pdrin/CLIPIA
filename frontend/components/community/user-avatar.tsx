import { cn } from "@/lib/utils";

export function UserAvatar({ name, url, className }: { name: string; url: string | null; className?: string }) {
  return (
    <span
      className={cn(
        "flex size-9 shrink-0 items-center justify-center overflow-hidden rounded-full bg-gradient-to-br from-brand to-brand-2 text-xs font-bold text-white",
        className,
      )}
    >
      {url ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={url} alt="" className="size-full object-cover" />
      ) : (
        (name || "?").slice(0, 2).toUpperCase()
      )}
    </span>
  );
}
