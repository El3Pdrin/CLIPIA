"use client";
import { Share2 } from "lucide-react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { toast } from "@/components/ui/toast";
import { useShare } from "@/hooks/use-community";
import type { Post } from "@/lib/types";
import { formatCompact } from "./time-ago";

function postUrl(id: string) {
  return `${window.location.origin}/app/comunidade/post/${id}`;
}

export function ShareButton({ post }: { post: Post }) {
  const share = useShare();
  const disabled = post.visibility === "private" || post.status !== "active";

  const record = (channel: string) => share.mutate({ id: post.id, channel });
  const external = (channel: string, href: string) => {
    window.open(href, "_blank", "noopener,noreferrer");
    record(channel);
  };
  const url = typeof window === "undefined" ? "" : postUrl(post.id);
  const text = encodeURIComponent(`${post.title} — via CLIPIA`);

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          disabled={disabled}
          className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-sm text-fg-muted transition-colors hover:bg-card-2 hover:text-fg disabled:opacity-40"
          aria-label="Compartilhar"
        >
          <Share2 className="size-4" /> {formatCompact(post.share_count)}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuItem
          onSelect={async () => {
            try {
              await navigator.clipboard.writeText(postUrl(post.id));
              toast.success("Link copiado");
              record("link");
            } catch {
              toast.error("Não foi possível copiar o link");
            }
          }}
        >
          Copiar link
        </DropdownMenuItem>
        {typeof navigator !== "undefined" && "share" in navigator && (
          <DropdownMenuItem
            onSelect={async () => {
              try {
                await navigator.share({ title: post.title, url: postUrl(post.id) });
                record("native");
              } catch {
                /* cancelado pelo usuário */
              }
            }}
          >
            Compartilhar…
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onSelect={() => external("whatsapp", `https://wa.me/?text=${text}%20${encodeURIComponent(url)}`)}>WhatsApp</DropdownMenuItem>
        <DropdownMenuItem onSelect={() => external("telegram", `https://t.me/share/url?url=${encodeURIComponent(url)}&text=${text}`)}>Telegram</DropdownMenuItem>
        <DropdownMenuItem onSelect={() => external("x", `https://x.com/intent/post?url=${encodeURIComponent(url)}&text=${text}`)}>X</DropdownMenuItem>
        <DropdownMenuItem onSelect={() => external("facebook", `https://www.facebook.com/sharer/sharer.php?u=${encodeURIComponent(url)}`)}>Facebook</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
