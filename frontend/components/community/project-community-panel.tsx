"use client";
import * as React from "react";
import Link from "next/link";
import { Globe, Send } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useMyPosts } from "@/hooks/use-community";
import { formatCompact } from "./time-ago";
import { formatSeconds } from "@/lib/format";
import type { Asset, ProjectDetail } from "@/lib/types";
import { PostMenu } from "./post-card";
import { PublishDialog } from "./publish-dialog";

/** Vídeos finalizados do projeto (mais recente por cena/render) elegíveis à publicação. */
function publishable(project: ProjectDetail): Asset[] {
  const seen = new Set<string>();
  const out: Asset[] = [];
  for (const a of project.assets) {
    if (!["render", "clip"].includes(a.kind) || !a.content_type.startsWith("video/")) continue;
    const key = a.kind === "clip" ? `clip:${a.scene_id}` : "render";
    if (seen.has(key)) continue; // assets vêm do mais recente para o mais antigo
    seen.add(key);
    out.push(a);
  }
  return out;
}

export function ProjectCommunityPanel({ project }: { project: ProjectDetail }) {
  const mine = useMyPosts(project.id);
  const [target, setTarget] = React.useState<Asset | null>(null);
  const posts = mine.data?.items ?? [];
  const published = new Set(posts.map((p) => p.asset_id));
  const all = publishable(project);
  const assets = all.filter((a) => !published.has(a.id));
  if (!all.length) return null;
  const sceneTitle = (a: Asset) => project.scenes.find((s) => s.id === a.scene_id)?.title;
  return (
    <Card className="mb-6 p-4">
      <div className="mb-3 flex items-center gap-2">
        <Globe className="size-4 text-brand-light" />
        <h2 className="font-semibold">Comunidade</h2>
        <span className="text-xs text-fg-muted">Seu projeto é privado. Publique só o que quiser compartilhar.</span>
      </div>
      {posts.length > 0 && (
        <ul className="mb-3 space-y-2">
          {posts.map((p) => (
            <li key={p.id} className="flex items-center gap-3 rounded-xl border border-line bg-card-2 px-3 py-2">
              <Link href={`/app/comunidade/post/${p.id}`} className="min-w-0 flex-1 truncate text-sm font-medium hover:text-brand-light">
                {p.title}
              </Link>
              {p.status === "removed" ? (
                <Badge variant="destructive">Removida</Badge>
              ) : (
                <Badge variant={p.visibility === "public" ? "success" : "warning"}>
                  {p.visibility === "public" ? "Pública" : p.visibility === "unlisted" ? "Não listada" : "Privada"}
                </Badge>
              )}
              <span className="hidden text-xs text-fg-muted sm:inline">
                {formatCompact(p.view_count)} views · {formatCompact(p.like_count)} curtidas
              </span>
              <PostMenu post={p} />
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap gap-2">
        {assets.map((a, i) => (
          <Button key={a.id} variant="secondary" size="sm" onClick={() => setTarget(a)}>
            <Send /> Publicar {a.kind === "clip" ? sceneTitle(a) ?? `clipe ${i + 1}` : "vídeo"}
            {a.duration_seconds ? <span className="text-fg-muted">({formatSeconds(a.duration_seconds)})</span> : null}
          </Button>
        ))}
      </div>
      {target && (
        <PublishDialog
          projectId={project.id}
          asset={target}
          defaultTitle={target.kind === "clip" ? sceneTitle(target) ?? project.title : project.title}
          defaultCategory={project.type === "clips" ? "clipes" : project.type === "youtube" ? "youtube" : "video-3d"}
          open={!!target}
          onOpenChange={(v) => !v && setTarget(null)}
        />
      )}
    </Card>
  );
}
