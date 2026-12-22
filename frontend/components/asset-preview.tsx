"use client";
import { Download, FileJson, Film } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorAlert } from "@/components/api-error";
import { useFileUrl } from "@/hooks/use-projects";
import type { Asset } from "@/lib/types";

export function MockPreviewCard() {
  return (
    <div className="flex aspect-video w-full flex-col items-center justify-center gap-2 rounded-2xl border border-dashed border-[#3a3a3a] bg-bg-alt p-6 text-center">
      <FileJson className="size-8 text-brand-light" />
      <p className="font-medium">Prévia mock — sem vídeo real</p>
      <p className="max-w-xs text-xs text-fg-muted">Os provedores de IA estão em modo de demonstração. O arquivo gerado é um manifesto de teste.</p>
    </div>
  );
}

export function AssetPreview({ assetId, asset, title }: { assetId: string | null | undefined; asset?: Asset | null; title?: string }) {
  const { data, isLoading, error } = useFileUrl(assetId);
  if (!assetId) {
    return (
      <div className="flex aspect-video w-full items-center justify-center rounded-2xl border border-line-soft bg-gradient-to-br from-card-2 to-bg-alt text-fg-subtle">
        <Film className="size-8" />
      </div>
    );
  }
  if (isLoading) return <Skeleton className="aspect-video w-full rounded-2xl" />;
  if (error) return <ErrorAlert error={error} />;
  const isMock = data?.is_mock || asset?.is_mock || asset?.content_type === "application/json";
  return (
    <div className="flex flex-col gap-3">
      {isMock ? (
        <MockPreviewCard />
      ) : (
        <video src={data?.url} controls playsInline className="w-full rounded-2xl border border-line bg-black" aria-label={title ?? "Vídeo"} />
      )}
      {data?.url && (
        <Button asChild variant="secondary" size="sm" className="self-start">
          <a href={data.url} target="_blank" rel="noopener noreferrer" download>
            <Download /> Baixar
          </a>
        </Button>
      )}
    </div>
  );
}
