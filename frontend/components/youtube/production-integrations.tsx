"use client";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Clapperboard, Globe } from "lucide-react";
import { errorMessage } from "@/components/api-error";
import { PublishDialog } from "@/components/community/publish-dialog";
import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/toast";
import { api } from "@/lib/api";
import type { Asset, Production } from "@/lib/types";

/** Ações independentes após a produção: Criar Clipes e Comunidade (nenhuma publica no YouTube). */
export function ProductionIntegrations({ p }: { p: Production }) {
  const router = useRouter();
  const qc = useQueryClient();
  const [publishing, setPublishing] = React.useState(false);
  const toClips = useMutation({
    mutationFn: () => api<{ project_id: string }>(`/youtube/productions/${p.id}/clips`, { method: "POST" }),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ["youtube", "production", p.id] }); router.push(`/app/projetos/${r.project_id}`); },
    onError: (e) => toast.error("Não foi possível criar o projeto de clipes", errorMessage(e)),
  });
  const ig = p.integrations;
  if (!p.render) return null;
  if (!ig.publishable) {
    return <p className="mt-4 border-t border-line pt-4 text-xs text-fg-muted">Transformar em clipes e publicar na Comunidade ficam disponíveis quando houver um vídeo MP4 final.</p>;
  }
  const r = p.render;
  const asset: Asset = { id: r.id, kind: "render", content_type: "video/mp4", size_bytes: 0, duration_seconds: r.duration_seconds,
    width: null, height: null, is_mock: r.is_mock, scene_id: null, meta: {}, created_at: "" };
  return (
    <div className="mt-4 space-y-3 border-t border-line pt-4">
      <div className="flex flex-wrap items-center gap-3">
        {ig.clips_project_id ? (
          <Button size="sm" variant="outline" asChild><Link href={`/app/projetos/${ig.clips_project_id}`}><Clapperboard className="size-3.5" />Abrir projeto de clipes</Link></Button>
        ) : (
          <Button size="sm" variant="outline" loading={toClips.isPending} onClick={() => toClips.mutate()}><Clapperboard className="size-3.5" />Transformar em clipes</Button>
        )}
        {ig.community_post_id ? (
          <Button size="sm" variant="outline" asChild><Link href={`/app/comunidade/post/${ig.community_post_id}`}><Globe className="size-3.5" />Ver na Comunidade</Link></Button>
        ) : (
          <Button size="sm" variant="outline" onClick={() => setPublishing(true)}><Globe className="size-3.5" />Publicar na Comunidade</Button>
        )}
      </div>
      <p className="text-xs text-fg-muted">
        O projeto de clipes reaproveita este vídeo sem novo envio nem cobrança; só o processamento dos cortes consome créditos, com custo exibido antes.
        Publicar na Comunidade é opcional e independente da publicação no YouTube.
      </p>
      <PublishDialog key={r.id} projectId={p.id} asset={asset} defaultTitle={p.metadata?.selected_title || p.title} defaultCategory="youtube"
        defaultDescription={p.metadata?.description?.slice(0, 2000) ?? ""}
        thumbnails={p.thumbnails.map((t) => ({ id: t.id, url: t.url, selected: t.selected }))}
        onPublished={() => qc.invalidateQueries({ queryKey: ["youtube", "production", p.id] })}
        open={publishing} onOpenChange={setPublishing} />
    </div>
  );
}
