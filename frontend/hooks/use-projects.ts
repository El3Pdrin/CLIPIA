"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { isActiveJob } from "@/lib/constants";
import type {
  ImportCheck,
  ImportPlatform,
  Asset,
  ClipUpdateIn,
  ClipsProcessIn,
  EditQuote,
  FileUrl,
  Job,
  LibraryAsset,
  Page,
  Project,
  ProjectDetail,
  Quote,
  Scene,
  StoryEditIn,
  StoryScript,
  StoryScriptIn,
  UserStats,
} from "@/lib/types";
import { invalidateBalance } from "./use-credits";

export function useProjects(type?: string, limit = 50, offset = 0, status?: string, published?: boolean,
  extra?: { youtube?: string; has_script?: boolean; enabled?: boolean }) {
  const { enabled = true, youtube, has_script } = extra ?? {};
  return useQuery({
    queryKey: ["projects", type ?? "all", limit, offset, status ?? "any", published ?? "any", youtube ?? "any", has_script ?? "any"],
    queryFn: () => api<Page<Project>>("/projects", { query: { type, limit, offset, status, published, youtube, has_script } }),
    enabled,
  });
}
export function useLibraryAssets(category: string | undefined, limit = 24) {
  return useQuery({
    queryKey: ["library", "assets", category, limit],
    queryFn: () => api<Page<LibraryAsset>>("/library/assets", { query: { category, limit } }),
    enabled: !!category,
  });
}
export function useMyStats() {
  return useQuery({
    queryKey: ["me", "stats"],
    queryFn: () => api<UserStats>("/users/me/stats"),
    refetchOnMount: "always",
  });
}

export function useProject(id: string | undefined) {
  return useQuery({
    queryKey: ["project", id],
    queryFn: () => api<ProjectDetail>(`/projects/${id}`),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data?.jobs?.some((j) => isActiveJob(j.status)) ? 4000 : false),
  });
}

export function useCreateProject() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { type: "clips" | "stories"; title: string }) => api<Project>("/projects", { method: "POST", body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["projects"] }),
  });
}

export function useRenameProject(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (title: string) => api<Project>(`/projects/${id}`, { method: "PATCH", body: { title } }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["project", id] });
      qc.invalidateQueries({ queryKey: ["projects"] });
    },
  });
}

export function useDeleteProject() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/projects/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["projects"] }),
  });
}

export function useJobs(limit = 50, offset = 0, poll = false) {
  return useQuery({
    queryKey: ["jobs", limit, offset],
    queryFn: () => api<Page<Job>>("/jobs", { query: { limit, offset } }),
    refetchInterval: (q) => (poll || q.state.data?.items.some((j) => isActiveJob(j.status)) ? 5000 : false),
  });
}

/** Polling de job enquanto queued/running. */
export function useJob(id: string | null | undefined, onDone?: (job: Job) => void) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: ["job", id],
    queryFn: async () => {
      const job = await api<Job>(`/jobs/${id}`);
      if (!isActiveJob(job.status)) {
        invalidateBalance(qc);
        if (job.project_id) qc.invalidateQueries({ queryKey: ["project", job.project_id] });
        onDone?.(job);
      }
      return job;
    },
    enabled: !!id,
    refetchInterval: (q) => (!q.state.data || isActiveJob(q.state.data.status) ? 2500 : false),
  });
}

export function useFileUrl(assetId: string | null | undefined) {
  return useQuery({
    queryKey: ["file-url", assetId],
    queryFn: () => api<FileUrl>(`/files/${assetId}/url`),
    enabled: !!assetId,
    staleTime: 60_000,
  });
}

// ---------- Clips ----------
export function useClipsQuote(projectId: string) {
  return useMutation({
    mutationFn: (body: ClipsProcessIn) => api<Quote>(`/clips/projects/${projectId}/quote`, { method: "POST", body }),
  });
}

export function useClipsProcess(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { body: ClipsProcessIn; idempotencyKey: string }) =>
      api<Job>(`/clips/projects/${projectId}/process`, { method: "POST", body: v.body, idempotencyKey: v.idempotencyKey }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["project", projectId] });
      invalidateBalance(qc);
    },
  });
}

export function useClipDryRun() {
  return useMutation({
    mutationFn: (v: { sceneId: string; body: ClipUpdateIn }) =>
      api<EditQuote>(`/clips/clips/${v.sceneId}`, { method: "PATCH", body: v.body, query: { dry_run: true } }),
  });
}

export function useClipUpdate(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { sceneId: string; body: ClipUpdateIn }) =>
      api<Scene>(`/clips/clips/${v.sceneId}`, { method: "PATCH", body: v.body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["project", projectId] }),
  });
}

export function useClipRender(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { sceneId: string; idempotencyKey: string }) =>
      api<Job>(`/clips/clips/${v.sceneId}/render`, { method: "POST", idempotencyKey: v.idempotencyKey }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["project", projectId] });
      invalidateBalance(qc);
    },
  });
}

// ---------- Stories ----------
export function useStoryScript(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: StoryScriptIn) => api<Job>(`/stories/projects/${projectId}/script`, { method: "POST", body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["project", projectId] }),
  });
}

export function useSaveScript(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: StoryScript) => api<ProjectDetail>(`/stories/projects/${projectId}/script`, { method: "PUT", body }),
    onSuccess: (p) => qc.setQueryData(["project", projectId], p),
  });
}

export function useStoryQuote(projectId: string) {
  return useMutation({ mutationFn: () => api<Quote>(`/stories/projects/${projectId}/quote`, { method: "POST" }) });
}

export function useStoryGenerate(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (idempotencyKey: string) =>
      api<Job>(`/stories/projects/${projectId}/generate`, { method: "POST", idempotencyKey }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["project", projectId] });
      invalidateBalance(qc);
    },
  });
}

export function useStoryEditQuote(projectId: string) {
  return useMutation({
    mutationFn: (body: Omit<StoryEditIn, "dry_run">) =>
      api<EditQuote>(`/stories/projects/${projectId}/edits`, { method: "POST", body: { ...body, dry_run: true } }),
  });
}

export function useStoryEdit(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { body: Omit<StoryEditIn, "dry_run">; idempotencyKey: string }) =>
      api<Job>(`/stories/projects/${projectId}/edits`, {
        method: "POST",
        body: { ...v.body, dry_run: false },
        idempotencyKey: v.idempotencyKey,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["project", projectId] });
      invalidateBalance(qc);
    },
  });
}

export type { Asset };

export function useImportCheck(projectId: string) {
  return useMutation({
    mutationFn: (body: { url: string; platform: ImportPlatform }) =>
      api<ImportCheck>(`/clips/projects/${projectId}/import/check`, { method: "POST", body }),
  });
}

export function useImportSource(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { body: { url: string; platform: ImportPlatform; rights_confirmed: boolean }; idempotencyKey: string }) =>
      api<Job>(`/clips/projects/${projectId}/import`, { method: "POST", body: v.body, idempotencyKey: v.idempotencyKey }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["project", projectId] }),
  });
}
