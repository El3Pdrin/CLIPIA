"use client";
import * as React from "react";
import { Clapperboard, Scissors } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { EmptyState } from "@/components/empty-state";
import { AssetPreview } from "@/components/asset-preview";
import { JobProgressView, JobTracker } from "@/components/job-progress";
import { SourcePicker } from "./source-picker";
import { ClipsProcessForm } from "./process-form";
import { ClipEditor } from "./clip-editor";
import { isActiveJob } from "@/lib/constants";
import { formatBytes, formatSeconds } from "@/lib/format";
import type { ProjectDetail } from "@/lib/types";
import { cn } from "@/lib/utils";

export function ClipsView({ project }: { project: ProjectDetail }) {
  const source = project.assets.find((a) => a.kind === "source");
  const clips = project.scenes.filter((s) => s.kind === "clip").sort((a, b) => (b.score ?? 0) - (a.score ?? 0) || a.index - b.index);
  const jobs = [...project.jobs].sort((a, b) => b.created_at.localeCompare(a.created_at));
  const activeJob = jobs.find((j) => isActiveJob(j.status));
  const lastProcess = jobs.find((j) => j.type.includes("process"));
  const lastImport = jobs.find((j) => j.type === "clips_import");
  const [selectedId, setSelectedId] = React.useState<string | null>(null);
  const [trackJob, setTrackJob] = React.useState<string | null>(null);
  const selected = clips.find((c) => c.id === selectedId) ?? clips[0];

  const assetFor = (id: string | null | undefined) => project.assets.find((a) => a.id === id) ?? null;
  const clipAssetId = (sceneId: string, outputId: string | null) =>
    outputId ?? project.assets.find((a) => a.scene_id === sceneId && (a.kind === "clip" || a.kind === "render"))?.id ?? null;

  if (!source) return <SourcePicker projectId={project.id} importJob={lastImport} />;
  const origin = source.meta?.origin as string | undefined;
  const originUrl = source.meta?.source_url as string | undefined;

  return (
    <div className="flex flex-col gap-6">
      <Card className="flex flex-wrap items-center gap-3 p-4 text-sm">
        <Clapperboard className="size-4 text-brand-light" />
        <span className="font-medium">Vídeo original</span>
        {origin && originUrl && (
          <a href={originUrl} target="_blank" rel="noopener noreferrer" className="max-w-full truncate text-brand-light hover:underline">
            {origin === "youtube" ? "YouTube" : "Twitch"} · {String(source.meta?.original_name ?? originUrl)}
          </a>
        )}
        <span className="text-fg-muted">{formatBytes(source.size_bytes)}</span>
        {source.duration_seconds != null && <span className="text-fg-muted">· {formatSeconds(source.duration_seconds)}</span>}
        {source.is_mock && <Badge variant="warning">mock</Badge>}
      </Card>

      {trackJob && <JobTracker jobId={trackJob} onDone={() => setTrackJob(null)} />}
      {!trackJob && activeJob && <JobTracker jobId={activeJob.id} />}
      {!activeJob && !trackJob && lastProcess?.status === "failed" && <JobProgressView job={lastProcess} />}

      {!clips.length && !activeJob && !trackJob && <ClipsProcessForm projectId={project.id} onStarted={setTrackJob} />}

      {clips.length > 0 && (
        <div className="flex flex-col gap-8">
          <div>
            <h2 className="section-title mb-4">Clips gerados <span className="text-fg-subtle">({clips.length})</span></h2>
            <div className="grid grid-cols-1 gap-3 min-[420px]:grid-cols-2 md:grid-cols-3 xl:grid-cols-4">
            {clips.map((c, i) => (
              <button
                key={c.id}
                onClick={() => setSelectedId(c.id)}
                className={cn(
                  "lift group flex min-w-0 flex-col overflow-hidden rounded-2xl border text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand",
                  selected?.id === c.id ? "border-brand bg-card-2 hover:border-brand" : "border-line-soft bg-card",
                )}
              >
                <span className="relative flex aspect-video w-full items-center justify-center bg-gradient-to-br from-card-2 to-bg-alt">
                  <span className={cn("text-4xl font-semibold tracking-tight transition-colors", selected?.id === c.id ? "text-brand" : "text-fg-subtle group-hover:text-fg-muted")}>{i + 1}</span>
                  {c.dirty?.length > 0 && <Badge variant="warning" className="absolute right-2 top-2">não renderizado</Badge>}
                </span>
                <div className="w-full min-w-0 p-3.5">
                  <p className="truncate text-[15px] font-semibold tracking-tight">{c.title || `Clip ${i + 1}`}</p>
                  <p className="text-xs text-fg-muted">
                    {formatSeconds(c.start_seconds)} – {formatSeconds(c.end_seconds)}
                    {c.score != null && ` · Score ${Math.round(c.score * (c.score <= 1 ? 100 : 1))}`}
                  </p>
                </div>
              </button>
            ))}
            </div>
          </div>
          {selected ? (
            <div className="grid gap-6 lg:grid-cols-2">
              <AssetPreview
                assetId={clipAssetId(selected.id, selected.output_asset_id)}
                asset={assetFor(clipAssetId(selected.id, selected.output_asset_id))}
                title={selected.title ?? undefined}
              />
              <ClipEditor key={selected.id} projectId={project.id} scene={selected} onRenderStarted={setTrackJob} />
            </div>
          ) : (
            <EmptyState icon={Scissors} title="Selecione um clip" />
          )}
        </div>
      )}
    </div>
  );
}
