import type { Package } from "./types";

export const FALLBACK_PACKAGES: Package[] = [
  { id: "pequeno", name: "Pequeno", credits: 100, price_cents: 2490, price_label: "R$ 24,90", price_per_credit_cents: 24.9 },
  { id: "medio", name: "Médio", credits: 250, price_cents: 5490, price_label: "R$ 54,90", price_per_credit_cents: 21.96 },
  { id: "grande", name: "Grande", credits: 600, price_cents: 11990, price_label: "R$ 119,90", price_per_credit_cents: 19.98 },
  { id: "premium", name: "Premium", credits: 1500, price_cents: 24990, price_label: "R$ 249,90", price_per_credit_cents: 16.66 },
];

export const STORY_DURATIONS = [30, 60, 120, 300] as const;
export const FALLBACK_STORY_PRICES: Record<string, number> = { "30": 18, "60": 30, "120": 55, "300": 125 };

export const VIDEO_TYPES = ["video/mp4", "video/quicktime", "video/webm", "video/x-matroska"];
export const VIDEO_EXTS = [".mp4", ".mov", ".webm", ".mkv"];
export const MAX_UPLOAD_BYTES = 2 * 1024 ** 3; // 2 GB

export const ACTIVE_JOB_STATUSES = ["queued", "running"];

export const JOB_STATUS_LABEL: Record<string, string> = {
  queued: "Na fila",
  running: "Processando",
  succeeded: "Concluído",
  failed: "Falhou",
  cancelled: "Cancelado",
};

export const REFUND_STATUS_LABEL: Record<string, string> = {
  none: "—",
  pending: "Reembolso pendente",
  refunded: "Reembolsado",
  denied: "Reembolso negado",
};

export const PAYMENT_STATUS_LABEL: Record<string, string> = {
  pending: "Pendente",
  approved: "Aprovado",
  rejected: "Recusado",
  refunded: "Estornado",
};

export const PROJECT_STATUS_LABEL: Record<string, string> = {
  draft: "Rascunho",
  uploaded: "Vídeo enviado",
  processing: "Processando",
  script_ready: "Roteiro pronto",
  generating: "Gerando",
  ready: "Pronto",
  completed: "Concluído",
  failed: "Falhou",
};

export const JOB_TYPE_LABEL: Record<string, string> = {
  clips_import: "Download do vídeo",
  clips_process: "Processar clips",
  clips_render: "Renderizar clip",
  story_script: "Gerar roteiro",
  story_generate: "Gerar story",
  story_edit: "Edição de story",
  yt_idea_analysis: "Análise de vídeo de referência",
  yt_style_analysis: "Análise de referência de estilo",
  yt_script: "Roteiro do vídeo (YouTube)",
  yt_script_tool: "Ferramenta de roteiro (YouTube)",
  yt_produce: "Produção do vídeo (YouTube)",
  yt_scene_image: "Regeneração de cena (YouTube)",
  yt_thumbnail: "Thumbnails (YouTube)",
  yt_metadata: "Títulos, descrição e tags",
  yt_auto: "Produção automática (YouTube)",
};

/** Página de destino de um job a partir do tipo (Estúdio YouTube abre a produção, demais abrem o projeto). */
export function jobHref(type: string, projectId: string | null | undefined): string | null {
  if (!projectId) return null;
  if (type === "yt_idea_analysis") return "/app/youtube/ideias";
  if (type === "yt_style_analysis") return "/app/youtube/estilos";
  return type.startsWith("yt_") ? `/app/youtube/produzir/${projectId}` : `/app/projetos/${projectId}`;
}

export const PROVIDER_LABEL: Record<string, string> = {
  llm: "Roteiros (LLM)",
  image: "Imagens",
  animation: "Animação",
  tts: "Narração (TTS)",
  transcription: "Transcrição",
  storage: "Armazenamento",
  payment: "Pagamentos",
};

export function isActiveJob(status: string | undefined | null) {
  return !!status && ACTIVE_JOB_STATUSES.includes(status);
}

export function isVideoFile(file: File): boolean {
  const name = file.name.toLowerCase();
  return VIDEO_TYPES.includes(file.type) || VIDEO_EXTS.some((e) => name.endsWith(e));
}

/** Agrupamento visual dos status reais de projeto (não existe status "arquivado" no backend). */
export const PROJECT_STATUS_GROUP: Record<string, "andamento" | "concluido" | "falha"> = {
  draft: "andamento", uploaded: "andamento", processing: "andamento", script_ready: "andamento", generating: "andamento",
  ready: "concluido", completed: "concluido", failed: "falha",
};
