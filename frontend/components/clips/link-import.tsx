"use client";
import * as React from "react";
import { CheckCircle2, Link2, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ErrorAlert } from "@/components/api-error";
import { newIdempotencyKey } from "@/lib/api";
import { formatSeconds } from "@/lib/format";
import { useImportCheck, useImportSource } from "@/hooks/use-projects";
import type { ImportPlatform, Job } from "@/lib/types";

const COPY: Record<ImportPlatform, { label: string; placeholder: string; hint: string; pattern: RegExp; invalid: string }> = {
  youtube: {
    label: "Link do vídeo do YouTube",
    placeholder: "https://www.youtube.com/watch?v=…",
    hint: "Vídeos públicos ou não listados (watch, youtu.be ou Shorts). Lives em andamento, vídeos privados, com restrição de idade ou exclusivos para membros não podem ser importados.",
    pattern: /^(https?:\/\/)?((www|m|music)\.)?(youtube\.com|youtu\.be)\//i,
    invalid: "Informe um link do YouTube (youtube.com ou youtu.be).",
  },
  twitch: {
    label: "Link do clipe da Twitch",
    placeholder: "https://clips.twitch.tv/…",
    hint: "Somente clipes (clips.twitch.tv/… ou twitch.tv/canal/clip/…). VODs e transmissões ao vivo não são suportados — crie um clipe do trecho na Twitch.",
    pattern: /^(https?:\/\/)?((www|m|clips)\.)?twitch\.tv\//i,
    invalid: "Informe um link de clipe da Twitch.",
  },
};

export function LinkImport({ projectId, platform, onStarted }: { projectId: string; platform: ImportPlatform; onStarted: (job: Job) => void }) {
  const c = COPY[platform];
  const check = useImportCheck(projectId);
  const imp = useImportSource(projectId);
  const [url, setUrl] = React.useState("");
  const [rights, setRights] = React.useState(false);
  const [localError, setLocalError] = React.useState<string | null>(null);
  const keyRef = React.useRef<string>("");
  const checked = check.data && check.variables?.url === url.trim() ? check.data : null;

  const verify = (e: React.FormEvent) => {
    e.preventDefault();
    const v = url.trim();
    if (!c.pattern.test(v)) return setLocalError(c.invalid);
    setLocalError(null);
    imp.reset();
    keyRef.current = newIdempotencyKey();
    check.mutate({ url: v, platform });
  };

  const start = async () => {
    if (!checked || !rights) return;
    try {
      const job = await imp.mutateAsync({ body: { url: url.trim(), platform, rights_confirmed: true }, idempotencyKey: keyRef.current });
      onStarted(job);
    } catch {
      /* ErrorAlert */
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <form onSubmit={verify} noValidate className="flex flex-col gap-2">
        <Label htmlFor={`url-${platform}`}>{c.label}</Label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <div className="relative flex-1">
            <Link2 className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-fg-muted" />
            <Input
              id={`url-${platform}`}
              type="url"
              inputMode="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder={c.placeholder}
              className="pl-9"
              maxLength={500}
            />
          </div>
          <Button type="submit" variant="secondary" loading={check.isPending} disabled={!url.trim()}>
            <Search /> Verificar link
          </Button>
        </div>
        <p className="text-xs text-fg-muted">{c.hint}</p>
      </form>
      {localError && <ErrorAlert error={new Error(localError)} />}
      {check.error && !localError && <ErrorAlert error={check.error} />}

      {checked && (
        <div className="flex flex-col gap-4 rounded-2xl border border-line bg-bg2 p-4">
          <div className="flex gap-4">
            {checked.thumbnail_url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={checked.thumbnail_url} alt="" className="aspect-video w-36 shrink-0 rounded-lg object-cover" />
            ) : (
              <div className="flex aspect-video w-36 shrink-0 items-center justify-center rounded-lg bg-card-2">
                <Link2 className="size-6 text-brand-light" />
              </div>
            )}
            <div className="min-w-0 flex-1">
              <p className="line-clamp-2 font-medium">{checked.title ?? "Vídeo identificado"}</p>
              {checked.author && <p className="text-sm text-fg-muted">{checked.author}</p>}
              <p className="mt-1 flex items-center gap-1 text-xs text-emerald-300">
                <CheckCircle2 className="size-3.5" />
                {checked.verified ? "Vídeo encontrado e público" : "Link válido — a disponibilidade será confirmada durante a importação"}
                {checked.duration_seconds ? ` · ${formatSeconds(checked.duration_seconds)}` : ""}
              </p>
            </div>
          </div>
          <label className="flex cursor-pointer items-start gap-3 text-sm">
            <input type="checkbox" checked={rights} onChange={(e) => setRights(e.target.checked)} className="mt-0.5 size-4 accent-[var(--color-brand)]" />
            <span>
              Confirmo que sou o titular deste conteúdo ou tenho autorização do titular para baixá-lo e editá-lo, conforme os termos da
              plataforma.
            </span>
          </label>
          {imp.error && <ErrorAlert error={imp.error} />}
          <Button onClick={start} disabled={!rights} loading={imp.isPending} className="self-start">
            Importar vídeo
          </Button>
          <p className="text-xs text-fg-muted">A importação não consome créditos. Os créditos só são cobrados ao gerar os cortes.</p>
        </div>
      )}
    </div>
  );
}
