import { config } from "./config";

export class ApiError extends Error {
  status: number;
  detail: unknown;
  /** Corpo completo da resposta de erro (ex.: `required` e `balance` em 402). */
  body: unknown;
  constructor(status: number, message: string, detail?: unknown, body?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.body = body;
  }
}

export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

function detailToMessage(detail: unknown, status: number): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : null))
      .filter(Boolean);
    if (msgs.length) return msgs.join("; ");
  }
  return defaultMessage(status);
}

export function defaultMessage(status: number): string {
  switch (status) {
    case 0:
      return "Não foi possível conectar ao servidor. Verifique sua conexão.";
    case 401:
      return "Sessão expirada. Faça login novamente.";
    case 402:
      return "Saldo insuficiente.";
    case 403:
      return "Acesso negado.";
    case 404:
      return "Recurso não encontrado.";
    case 409:
      return "Conflito: esta ação já foi processada.";
    case 422:
      return "Dados inválidos.";
    case 429:
      return "Muitas requisições. Aguarde alguns instantes e tente novamente.";
    case 503:
      return "Aguardando configuração do provedor.";
    default:
      return "Ocorreu um erro inesperado. Tente novamente.";
  }
}

export type ApiOptions = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  /** Envia Idempotency-Key. `true` gera uma nova; string usa a informada. */
  idempotencyKey?: string | boolean;
  query?: Record<string, string | number | boolean | undefined | null>;
  signal?: AbortSignal;
};

export function buildUrl(path: string, query?: ApiOptions["query"]): string {
  const url = `${config.apiUrl}${path.startsWith("/") ? path : `/${path}`}`;
  if (!query) return url;
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return s ? `${url}${url.includes("?") ? "&" : "?"}${s}` : url;
}

export async function api<T = unknown>(path: string, opts: ApiOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (opts.idempotencyKey) {
    headers["Idempotency-Key"] = typeof opts.idempotencyKey === "string" ? opts.idempotencyKey : newIdempotencyKey();
  }
  let res: Response;
  try {
    res = await fetch(buildUrl(path, opts.query), {
      method: opts.method ?? "GET",
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      credentials: "include",
      signal: opts.signal,
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(0, defaultMessage(0));
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: unknown = undefined;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    const detail = data && typeof data === "object" && "detail" in data ? (data as { detail: unknown }).detail : data;
    throw new ApiError(res.status, detailToMessage(detail, res.status), detail, data);
  }
  return data as T;
}

/** Upload multipart via XHR (progresso + cookies). */
export function uploadWithProgress<T>(
  path: string,
  file: File,
  onProgress?: (pct: number) => void,
  field = "file",
): { promise: Promise<T>; abort: () => void } {
  const xhr = new XMLHttpRequest();
  const promise = new Promise<T>((resolve, reject) => {
    xhr.open("POST", buildUrl(path));
    xhr.withCredentials = true;
    xhr.setRequestHeader("Accept", "application/json");
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable && onProgress) onProgress(Math.round((ev.loaded / ev.total) * 100));
    };
    xhr.onload = () => {
      let data: unknown = undefined;
      try {
        data = xhr.responseText ? JSON.parse(xhr.responseText) : undefined;
      } catch {
        data = xhr.responseText;
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data as T);
      else {
        const detail = data && typeof data === "object" && "detail" in data ? (data as { detail: unknown }).detail : data;
        reject(new ApiError(xhr.status, detailToMessage(detail, xhr.status), detail));
      }
    };
    xhr.onerror = () => reject(new ApiError(0, defaultMessage(0)));
    xhr.onabort = () => reject(new ApiError(0, "Envio cancelado."));
    const fd = new FormData();
    fd.append(field, file);
    xhr.send(fd);
  });
  return { promise, abort: () => xhr.abort() };
}

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError;
}

/** Upload multipart de vários arquivos + campos de texto (cookies incluídos). */
export async function uploadFiles<T>(path: string, files: File[], fields: Record<string, string> = {}, field = "files"): Promise<T> {
  const fd = new FormData();
  for (const f of files) fd.append(field, f);
  for (const [k, v] of Object.entries(fields)) fd.append(k, v);
  let res: Response;
  try {
    res = await fetch(buildUrl(path), { method: "POST", credentials: "include", headers: { Accept: "application/json" }, body: fd });
  } catch {
    throw new ApiError(0, defaultMessage(0));
  }
  const data = await res.json().catch(() => undefined);
  if (!res.ok) {
    const detail = data && typeof data === "object" && "detail" in data ? (data as { detail: unknown }).detail : data;
    throw new ApiError(res.status, detailToMessage(detail, res.status), detail, data);
  }
  return data as T;
}
