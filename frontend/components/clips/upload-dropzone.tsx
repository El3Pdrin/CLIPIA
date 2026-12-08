"use client";
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { FileVideo, UploadCloud, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { ErrorAlert } from "@/components/api-error";
import { uploadWithProgress } from "@/lib/api";
import { MAX_UPLOAD_BYTES, isVideoFile } from "@/lib/constants";
import { formatBytes } from "@/lib/format";
import type { Asset } from "@/lib/types";
import { cn } from "@/lib/utils";

export function validateVideo(file: File): string | null {
  if (!isVideoFile(file)) return "Formato não suportado. Envie MP4, MOV, WEBM ou MKV.";
  if (file.size > MAX_UPLOAD_BYTES) return `Arquivo muito grande. Máximo de ${formatBytes(MAX_UPLOAD_BYTES)}.`;
  if (file.size === 0) return "Arquivo vazio.";
  return null;
}

export function UploadDropzone({ projectId, onUploaded, bare }: { projectId: string; onUploaded?: (a: Asset) => void; bare?: boolean }) {
  const qc = useQueryClient();
  const inputRef = React.useRef<HTMLInputElement>(null);
  const abortRef = React.useRef<(() => void) | null>(null);
  const [drag, setDrag] = React.useState(false);
  const [file, setFile] = React.useState<File | null>(null);
  const [progress, setProgress] = React.useState(0);
  const [uploading, setUploading] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);

  const pick = (f: File | undefined) => {
    if (!f) return;
    const msg = validateVideo(f);
    setError(msg ? new Error(msg) : null);
    setFile(msg ? null : f);
  };

  const start = async () => {
    if (!file) return;
    setUploading(true);
    setError(null);
    setProgress(0);
    const { promise, abort } = uploadWithProgress<Asset>(`/clips/projects/${projectId}/upload`, file, setProgress);
    abortRef.current = abort;
    try {
      const asset = await promise;
      onUploaded?.(asset);
      qc.invalidateQueries({ queryKey: ["project", projectId] });
    } catch (e) {
      setError(e);
    } finally {
      setUploading(false);
      abortRef.current = null;
    }
  };

  const Wrapper = bare ? "div" : Card;
  return (
    <Wrapper className={bare ? undefined : "p-6"}>
      {bare ? (
        <p className="text-sm text-fg-muted">MP4, MOV, WEBM ou MKV · até {formatBytes(MAX_UPLOAD_BYTES)}</p>
      ) : (
        <>
          <h2 className="text-lg font-semibold">1. Envie seu vídeo</h2>
          <p className="mt-1 text-sm text-fg-muted">MP4, MOV, WEBM ou MKV · até {formatBytes(MAX_UPLOAD_BYTES)}</p>
        </>
      )}
      <div
        role="button"
        tabIndex={0}
        onClick={() => !uploading && inputRef.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          pick(e.dataTransfer.files?.[0]);
        }}
        className={cn(
          "mt-4 flex cursor-pointer flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed px-6 py-12 text-center transition-colors",
          drag ? "border-brand bg-brand/10" : "border-line bg-bg2 hover:border-brand/50",
        )}
      >
        <UploadCloud className="size-10 text-brand-light" />
        <p className="font-medium">Arraste o vídeo aqui ou clique para selecionar</p>
        <input
          ref={inputRef}
          type="file"
          accept=".mp4,.mov,.webm,.mkv,video/mp4,video/quicktime,video/webm,video/x-matroska"
          className="hidden"
          data-testid="file-input"
          onChange={(e) => pick(e.target.files?.[0])}
        />
      </div>
      {file && (
        <div className="mt-4 flex items-center gap-3 rounded-xl border border-line bg-bg2 p-3">
          <FileVideo className="size-5 text-brand-light" />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium">{file.name}</p>
            <p className="text-xs text-fg-muted">{formatBytes(file.size)}</p>
            {uploading && <Progress value={progress} className="mt-2" />}
          </div>
          {uploading ? (
            <Button variant="ghost" size="sm" onClick={() => abortRef.current?.()}>
              Cancelar
            </Button>
          ) : (
            <Button variant="ghost" size="icon" onClick={() => setFile(null)} aria-label="Remover arquivo">
              <X />
            </Button>
          )}
        </div>
      )}
      {error ? <ErrorAlert error={error} className="mt-4" /> : null}
      <Button className="mt-4" disabled={!file} loading={uploading} onClick={start}>
        {uploading ? `Enviando… ${progress}%` : "Enviar vídeo"}
      </Button>
    </Wrapper>
  );
}
