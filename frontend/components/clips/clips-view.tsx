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
        <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
          <div className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold text-fg-muted">Clips gerados ({clips.length})</h2>
            {clips.map((c, i) => (
              <button
                key={c.id}
                onClick={() => setSelectedId(c.id)}
                className={cn(
                  "flex items-center gap-3 rounded-xl border p-3 text-left transition-colors",
                  selected?.id === c.id ? "border-brand/60 bg-brand/10" : "border-line bg-card hover:border-brand/40",
                )}
              >
                <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-bg2 text-xs font-bold text-brand-light">{i + 1}</span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{c.title || `Clip ${i + 1}`}</p>
                  <p className="text-xs text-fg-muted">
                    {formatSeconds(c.start_seconds)} – {formatSeconds(c.end_seconds)}
                    {c.score != null && ` · Score ${Math.round(c.score * (c.score <= 1 ? 100 : 1))}`}
                  </p>
                </div>
                {c.dirty?.length > 0 && <Badge variant="warning">não renderizado</Badge>}
              </button>
            ))}
          </div>
          {selected ? (
            <div className="grid gap-6 xl:grid-cols-2">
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
