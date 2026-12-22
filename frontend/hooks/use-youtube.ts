"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, uploadFiles } from "@/lib/api";
import { invalidateBalance } from "./use-credits";
import type {
  IdeaSearchFilters,
  IdeaSearchResponse,
  IdeaSearchResult,
  IdeasConfig,
  Job,
  YoutubeChannel,
  YoutubeChannelList,
  YoutubeIdea,
  AnalyticsReport,
  Batch,
  AnalyticsVideoDetail,
  Publication,
  PublicationAttempt,
  PublicationList,
  YoutubeOverview,
  TemplatesCatalog,
  YoutubeTemplate,
  EditingStyle,
  StylesResponse,
  Production,
  ProductionSummary,
  VoiceCatalog,
} from "@/lib/types";

export function useYoutubeOverview() {
  return useQuery({
    queryKey: ["youtube", "overview"],
    queryFn: () => api<YoutubeOverview>("/youtube/overview"),
    refetchOnMount: "always",
  });
}

export function useVoices(language: string) {
  return useQuery({
    queryKey: ["youtube", "voices", language],
    queryFn: () => api<VoiceCatalog>(`/youtube/productions/voices?language=${encodeURIComponent(language || "pt-BR")}`),
    staleTime: 10 * 60_000,
  });
}

export function useYoutubeChannels() {
  return useQuery({
    queryKey: ["youtube", "channels"],
    queryFn: () => api<YoutubeChannelList>("/youtube/channels"),
    refetchOnMount: "always",
  });
}

function useInvalidateYoutube() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ["youtube"] });
}

/** Inicia o OAuth: o backend devolve a URL oficial do Google e o navegador é redirecionado. */
export function useConnectYoutube() {
  return useMutation({
    mutationFn: () => api<{ authorization_url: string }>("/youtube/channels/connect", { method: "POST" }),
    onSuccess: (r) => {
      window.location.assign(r.authorization_url);
    },
  });
}

export function useSyncChannel() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: (id: string) => api<YoutubeChannel>(`/youtube/channels/${id}/sync`, { method: "POST" }),
    onSettled: inv,
  });
}

export function useDefaultChannel() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: (id: string) => api<YoutubeChannel>(`/youtube/channels/${id}/default`, { method: "POST" }),
    onSettled: inv,
  });
}

export function useDisconnectChannel() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/youtube/channels/${id}`, { method: "DELETE" }),
    onSettled: inv,
  });
}

// ---------- Caçador de Ideias ----------
export function useIdeasConfig() {
  return useQuery({ queryKey: ["youtube", "ideas-config"], queryFn: () => api<IdeasConfig>("/youtube/ideas/config"), staleTime: 60_000 });
}

export function useIdeaSearch() {
  return useMutation({
    mutationFn: (f: IdeaSearchFilters) => api<IdeaSearchResponse>("/youtube/ideas/search", { method: "POST", body: f }),
  });
}

export function useIdeas() {
  return useQuery({ queryKey: ["youtube", "ideas"], queryFn: () => api<{ items: YoutubeIdea[] }>("/youtube/ideas") });
}

export type IdeaInput = {
  title: string;
  topic?: string;
  niche?: string;
  notes?: string;
  channel_id?: string | null;
  is_favorite?: boolean;
  reference?: Partial<IdeaSearchResult>;
};

export function useCreateIdea() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: (body: IdeaInput) => api<YoutubeIdea>("/youtube/ideas", { method: "POST", body }),
    onSuccess: inv,
  });
}

export function useUpdateIdea() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: ({ id, ...body }: Partial<Omit<YoutubeIdea, "reference">> & { id: string }) =>
      api<YoutubeIdea>(`/youtube/ideas/${id}`, { method: "PATCH", body }),
    onSuccess: inv,
  });
}

export function useDeleteIdea() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: (id: string) => api<void>(`/youtube/ideas/${id}`, { method: "DELETE" }),
    onSuccess: inv,
  });
}

export function useAnalyzeIdea() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<Job>(`/youtube/ideas/${id}/analyze`, { method: "POST", idempotencyKey: true }),
    onSuccess: () => invalidateBalance(qc),
  });
}

export function useTemplatesCatalog() {
  return useQuery({ queryKey: ["youtube", "templates", "catalog"], queryFn: () => api<TemplatesCatalog>("/youtube/templates/catalog"), staleTime: Infinity });
}

export function useTemplates() {
  return useQuery({ queryKey: ["youtube", "templates"], queryFn: () => api<{ items: YoutubeTemplate[] }>("/youtube/templates") });
}

export function useSaveTemplate() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: ({ id, body }: { id?: string; body: Record<string, unknown> }) =>
      api<YoutubeTemplate>(id ? `/youtube/templates/${id}` : "/youtube/templates", { method: id ? "PATCH" : "POST", body }),
    onSettled: inv,
  });
}

export function useTemplateAction() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: ({ id, action, channelId }: { id: string; action: "duplicate" | "default" | "delete"; channelId?: string }) =>
      action === "delete"
        ? api<YoutubeTemplate | undefined>(`/youtube/templates/${id}`, { method: "DELETE" })
        : api<YoutubeTemplate>(`/youtube/templates/${id}/${action}`, { method: "POST", body: action === "default" ? { channel_id: channelId ?? null } : undefined }),
    onSettled: inv,
  });
}

export function useStyles() {
  return useQuery({ queryKey: ["youtube", "styles"], queryFn: () => api<StylesResponse>("/youtube/styles") });
}

export function useCreateCustomStyle() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: ({ files, name, notes }: { files: File[]; name: string; notes: string }) =>
      uploadFiles<EditingStyle>("/youtube/styles/custom", files, { name, notes }),
    onSettled: inv,
  });
}

export function useAnalyzeStyle() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api<Job>(`/youtube/styles/custom/${id}/analyze`, { method: "POST", idempotencyKey: true }),
    onSuccess: () => invalidateBalance(qc),
  });
}

export function useUpdateCustomStyle() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: Record<string, unknown> }) =>
      api<EditingStyle>(`/youtube/styles/custom/${id}`, { method: "PATCH", body }),
    onSettled: inv,
  });
}

export function useDeleteCustomStyle() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: (id: string) => api<undefined>(`/youtube/styles/custom/${id}`, { method: "DELETE" }),
    onSettled: inv,
  });
}

export function useApplyStyle() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: ({ key, templateId, merge }: { key: string; templateId: string; merge: boolean }) =>
      api<YoutubeTemplate>(`/youtube/styles/${encodeURIComponent(key)}/apply`, { method: "POST", body: { template_id: templateId, merge } }),
    onSettled: inv,
  });
}

export function useProductions() {
  return useQuery({ queryKey: ["youtube", "productions"], queryFn: () => api<{ items: ProductionSummary[]; has_more: boolean }>("/youtube/productions") });
}

export function useProduction(id: string | undefined) {
  return useQuery({
    queryKey: ["youtube", "production", id],
    queryFn: () => api<Production>(`/youtube/productions/${id}`),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data?.running_job ? 2500 : false),
  });
}

export function useCreateProduction() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => api<Production>("/youtube/productions", { method: "POST", body }),
    onSettled: inv,
  });
}

/** Ações síncronas de uma produção (editar cena, reordenar, aprovar...). Atualiza o cache com a resposta. */
export function useProductionAction(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ path, method = "POST", body }: { path: string; method?: "POST" | "PATCH" | "PUT" | "DELETE"; body?: unknown }) =>
      api<Production>(`/youtube/productions/${id}${path}`, { method, body }),
    onSuccess: (p) => { if (p && typeof p === "object" && "scenes" in p) qc.setQueryData(["youtube", "production", id], p); },
    onSettled: () => qc.invalidateQueries({ queryKey: ["youtube", "productions"] }),
  });
}

export function useProductionUpload(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ path, file }: { path: string; file: File }) => uploadFiles<Production>(`/youtube/productions/${id}${path}`, [file], {}, "file"),
    onSuccess: (p) => qc.setQueryData(["youtube", "production", id], p),
  });
}

export function useStartProductionJob(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) =>
      api<Job>(`/youtube/productions/${id}${path}`, { method: "POST", body, idempotencyKey: true }),
    onSuccess: () => invalidateBalance(qc),
  });
}

export function usePublications(view: "queue" | "history") {
  return useQuery({
    queryKey: ["youtube", "publications", view],
    queryFn: () => api<PublicationList>("/youtube/publications", { query: { view } }),
    refetchInterval: (q) => (q.state.data?.items.some((p) => ["approved", "preparing", "uploading"].includes(p.status)) ? 2500 : false),
  });
}

export function usePublicationAction() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: ({ id, path = "", method = "POST", body }: { id: string; path?: string; method?: "POST" | "PATCH" | "DELETE"; body?: unknown }) =>
      api<Publication>(`/youtube/publications/${id}${path}`, { method, body }),
    onSettled: inv,
  });
}

export function useCreatePublication() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: (project_id: string) => api<Publication>("/youtube/publications", { method: "POST", body: { project_id } }),
    onSettled: inv,
  });
}

export function usePublicationHistory(id: string | null) {
  return useQuery({
    queryKey: ["youtube", "publication-history", id],
    queryFn: () => api<{ items: PublicationAttempt[] }>(`/youtube/publications/${id}/history`),
    enabled: !!id,
  });
}

export function useAuthorizeUpload() {
  return useMutation({
    mutationFn: (channel_id?: string) => api<{ authorization_url: string }>("/youtube/publications/authorize-upload", { method: "POST", body: { channel_id } }),
    onSuccess: (r) => { window.location.href = r.authorization_url; },
  });
}

export type AnalyticsQuery = { channel_id?: string; period: string; start?: string; end?: string };

export function useAnalytics(q: AnalyticsQuery) {
  return useQuery({
    queryKey: ["youtube", "analytics", q],
    queryFn: () => api<AnalyticsReport>("/youtube/analytics", { query: q }),
  });
}

export function useAnalyticsVideo(videoId: string | null, q: AnalyticsQuery) {
  return useQuery({
    queryKey: ["youtube", "analytics-video", videoId, q],
    queryFn: () => api<AnalyticsVideoDetail>(`/youtube/analytics/videos/${videoId}`, { query: q }),
    enabled: !!videoId && !!q.channel_id,
    retry: false,
  });
}

export function useSyncAnalytics() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: (channel_id: string) => api<{ analytics_status: string; analytics_error: string | null }>("/youtube/analytics/sync", { method: "POST", body: { channel_id } }),
    onSettled: inv,
  });
}

export function useAuthorizeAnalytics() {
  return useMutation({
    mutationFn: (body: { channel_id?: string; revenue: boolean }) => api<{ authorization_url: string }>("/youtube/analytics/authorize", { method: "POST", body }),
    onSuccess: (r) => { window.location.href = r.authorization_url; },
  });
}

export function useBatches() {
  return useQuery({
    queryKey: ["youtube", "batches"],
    queryFn: () => api<{ items: Batch[]; max_items: number }>("/youtube/batches"),
    refetchInterval: (q) => (q.state.data?.items.some((b) => b.status === "running") ? 4000 : false),
  });
}

export function useBatch(id: string | undefined) {
  const qc = useQueryClient();
  return useQuery({
    queryKey: ["youtube", "batch", id],
    queryFn: async () => {
      const prev = qc.getQueryData<Batch>(["youtube", "batch", id]);
      const b = await api<Batch>(`/youtube/batches/${id}`);
      if (prev && JSON.stringify(prev.counts) !== JSON.stringify(b.counts)) invalidateBalance(qc); // cada vídeo do lote consome créditos
      return b;
    },
    enabled: !!id,
    refetchInterval: (q) => (q.state.data && (q.state.data.status === "running" || q.state.data.counts.running > 0) ? 3000 : false),
  });
}

export function useCreateBatch() {
  const inv = useInvalidateYoutube();
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => api<Batch>("/youtube/batches", { method: "POST", body }),
    onSettled: inv,
  });
}

export function useBatchAction(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ path = "", method = "POST", body }: { path?: string; method?: "POST" | "PATCH" | "PUT" | "DELETE"; body?: unknown }) =>
      api<Batch>(`/youtube/batches/${id}${path}`, { method, body }),
    onSuccess: (b) => { if (b && typeof b === "object" && "items" in b) qc.setQueryData(["youtube", "batch", id], b); },
    onSettled: () => { invalidateBalance(qc); qc.invalidateQueries({ queryKey: ["youtube", "batches"] }); qc.invalidateQueries({ queryKey: ["youtube", "productions"] }); },
  });
}
