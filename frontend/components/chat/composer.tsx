"use client";
import * as React from "react";
import { CornerUpLeft, Film, ImageIcon, Loader2, Paperclip, Send, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/toast";
import { uploadAttachment, useSendMessage } from "@/hooks/use-chat";
import type { ChatAttachment, ChatConfig, ChatMessage } from "@/lib/types";

type Pending = { key: string; name: string; kind: "image" | "video"; preview?: string; progress: number; att?: ChatAttachment; abort?: () => void };

export function Composer({
  roomId,
  roomName,
  cfg,
  replyTo,
  onCancelReply,
  onTyping,
  disabledReason,
}: {
  roomId: string;
  roomName: string;
  cfg: ChatConfig | undefined;
  replyTo: ChatMessage | null;
  onCancelReply: () => void;
  onTyping: () => void;
  disabledReason?: string;
}) {
  const [body, setBody] = React.useState("");
  const [files, setFiles] = React.useState<Pending[]>([]);
  const send = useSendMessage(roomId);
  const input = React.useRef<HTMLInputElement>(null);
  const area = React.useRef<HTMLTextAreaElement>(null);
  const uploading = files.some((f) => !f.att);
  const maxChars = cfg?.max_chars ?? 4000;

  React.useEffect(() => {
    if (replyTo) area.current?.focus();
  }, [replyTo]);

  const autosize = () => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  };

  const addFiles = (list: FileList | null) => {
    if (!list) return;
    const max = cfg?.max_attachments ?? 4;
    const chosen = Array.from(list).slice(0, Math.max(0, max - files.length));
    if (list.length > chosen.length) toast.warning(`Máximo de ${max} anexos por mensagem`);
    for (const file of chosen) {
      const kind = file.type.startsWith("video/") ? "video" : "image";
      const limit = (kind === "video" ? cfg?.max_video_mb ?? 50 : cfg?.max_image_mb ?? 10) * 1024 * 1024;
      if (file.size > limit) {
        toast.error("Arquivo muito grande", `${file.name} excede ${limit / 1024 / 1024} MB`);
        continue;
      }
      const key = `${file.name}-${file.size}-${Math.random()}`;
      const preview = kind === "image" ? URL.createObjectURL(file) : undefined;
      const up = uploadAttachment(roomId, file, (p) => setFiles((fs) => fs.map((f) => (f.key === key ? { ...f, progress: p } : f))));
      setFiles((fs) => [...fs, { key, name: file.name, kind, preview, progress: 0, abort: up.abort }]);
      up.promise
        .then((att) => setFiles((fs) => fs.map((f) => (f.key === key ? { ...f, att, progress: 100 } : f))))
        .catch((e: Error) => {
          setFiles((fs) => fs.filter((f) => f.key !== key));
          if (e.message !== "Envio cancelado.") toast.error("Falha no envio do arquivo", e.message);
        });
    }
  };

  const remove = (f: Pending) => {
    f.abort?.();
    if (f.preview) URL.revokeObjectURL(f.preview);
    setFiles((fs) => fs.filter((x) => x.key !== f.key));
  };

  const submit = () => {
    const text = body.trim();
    const ids = files.flatMap((f) => (f.att ? [f.att.id] : []));
    if ((!text && !ids.length) || uploading || send.isPending) return;
    send.mutate(
      { body: text, reply_to_id: replyTo?.id ?? null, attachment_ids: ids },
      {
        onSuccess: () => {
          setBody("");
          files.forEach((f) => f.preview && URL.revokeObjectURL(f.preview));
          setFiles([]);
          onCancelReply();
          requestAnimationFrame(autosize);
        },
        onError: (e) => toast.error("Mensagem não enviada", e.message),
      },
    );
  };

  if (disabledReason) {
    return <div className="border-t border-line px-4 py-4 text-center text-sm text-fg-muted">{disabledReason}</div>;
  }

  return (
    <div className="border-t border-line bg-bg2/60 p-3">
      {replyTo && (
        <div className="mb-2 flex items-center gap-2 rounded-lg bg-card-2 px-3 py-1.5 text-xs">
          <CornerUpLeft className="size-3.5 text-brand-light" />
          <span className="text-fg-muted">Respondendo a</span>
          <span className="font-medium">{replyTo.author.name}</span>
          <span className="flex-1 truncate text-fg-muted">{replyTo.body}</span>
          <button type="button" onClick={onCancelReply} aria-label="Cancelar resposta" className="text-fg-muted hover:text-fg">
            <X className="size-3.5" />
          </button>
        </div>
      )}
      {files.length > 0 && (
        <div className="mb-2 flex flex-wrap gap-2">
          {files.map((f) => (
            <div key={f.key} className="relative flex size-16 items-center justify-center overflow-hidden rounded-lg border border-line bg-card-2">
              {f.preview ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={f.preview} alt="" className="size-full object-cover" />
              ) : f.kind === "video" ? (
                <Film className="size-6 text-fg-muted" />
              ) : (
                <ImageIcon className="size-6 text-fg-muted" />
              )}
              {!f.att && (
                <span className="absolute inset-0 flex items-center justify-center bg-black/60 text-[10px]">
                  <Loader2 className="mr-1 size-3 animate-spin" /> {f.progress}%
                </span>
              )}
              <button type="button" onClick={() => remove(f)} className="absolute right-0.5 top-0.5 rounded-full bg-black/70 p-0.5" aria-label={`Remover ${f.name}`}>
                <X className="size-3" />
              </button>
            </div>
          ))}
        </div>
      )}
      <div className="flex items-end gap-2">
        <input
          ref={input}
          type="file"
          className="hidden"
          multiple
          accept="image/jpeg,image/png,image/webp,image/gif,video/mp4,video/webm"
          onChange={(e) => {
            addFiles(e.target.files);
            e.target.value = "";
          }}
        />
        <Button type="button" variant="ghost" size="icon" onClick={() => input.current?.click()} aria-label="Anexar imagem ou vídeo">
          <Paperclip />
        </Button>
        <textarea
          ref={area}
          value={body}
          rows={1}
          maxLength={maxChars}
          placeholder={`Mensagem em #${roomName}`}
          aria-label={`Mensagem em ${roomName}`}
          onChange={(e) => {
            setBody(e.target.value);
            autosize();
            onTyping();
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
            if (e.key === "Escape" && replyTo) onCancelReply();
          }}
          className="max-h-[200px] min-h-10 flex-1 resize-none rounded-xl border border-line bg-card px-3 py-2.5 text-sm outline-none placeholder:text-fg-muted focus:border-brand/60"
        />
        <Button type="button" size="icon" onClick={submit} disabled={(!body.trim() && !files.length) || uploading} loading={send.isPending} aria-label="Enviar">
          <Send />
        </Button>
      </div>
      <p className="mt-1 hidden px-12 text-[10px] text-fg-muted sm:block">Enter envia · Shift+Enter quebra linha</p>
    </div>
  );
}
