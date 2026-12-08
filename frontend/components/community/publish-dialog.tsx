"use client";
import * as React from "react";
import { Eye, Globe, Link2, Lock } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { useCategories, usePublish, useUpdatePost } from "@/hooks/use-community";
import { useFileUrl } from "@/hooks/use-projects";
import type { Asset, Post, PostVisibility } from "@/lib/types";
import { cn } from "@/lib/utils";

const VISIBILITY: { v: PostVisibility; label: string; desc: string; icon: typeof Globe }[] = [
  { v: "public", label: "Pública", desc: "Aparece no feed e no seu perfil", icon: Globe },
  { v: "unlisted", label: "Não listada", desc: "Só quem tiver o link", icon: Link2 },
  { v: "private", label: "Privada", desc: "Só você", icon: Lock },
];

function PostFields({
  title,
  setTitle,
  description,
  setDescription,
  category,
  setCategory,
  visibility,
  setVisibility,
}: {
  title: string;
  setTitle: (v: string) => void;
  description: string;
  setDescription: (v: string) => void;
  category: string;
  setCategory: (v: string) => void;
  visibility: PostVisibility;
  setVisibility: (v: PostVisibility) => void;
}) {
  const cats = useCategories();
  return (
    <div className="space-y-4">
      <div className="space-y-1.5">
        <Label htmlFor="post-title">Título</Label>
        <Input id="post-title" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder="Dê um título chamativo" />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="post-desc">Descrição</Label>
        <Textarea id="post-desc" value={description} maxLength={2000} rows={3} onChange={(e) => setDescription(e.target.value)} placeholder="Conte sobre o vídeo (opcional)" />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="post-cat">Categoria</Label>
        <NativeSelect id="post-cat" value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">Sem categoria</option>
          {cats.data?.map((c) => (
            <option key={c.slug} value={c.slug}>
              {c.name}
            </option>
          ))}
        </NativeSelect>
      </div>
      <fieldset className="space-y-1.5">
        <legend className="mb-1.5 text-sm font-medium">Visibilidade</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {VISIBILITY.map((o) => (
            <button
              key={o.v}
              type="button"
              onClick={() => setVisibility(o.v)}
              aria-pressed={visibility === o.v}
              className={cn(
                "rounded-xl border p-3 text-left transition-colors",
                visibility === o.v ? "border-brand bg-brand/10" : "border-line hover:bg-card-2",
              )}
            >
              <o.icon className="size-4 text-brand-light" />
              <p className="mt-1 text-sm font-medium">{o.label}</p>
              <p className="text-xs text-fg-muted">{o.desc}</p>
            </button>
          ))}
        </div>
      </fieldset>
    </div>
  );
}

/** Publicação explícita: o usuário revisa a prévia e confirma. Nada é publicado automaticamente. */
export function PublishDialog({
  projectId,
  asset,
  defaultTitle,
  defaultCategory,
  defaultDescription,
  thumbnails,
  open,
  onOpenChange,
  onPublished,
}: {
  projectId: string;
  asset: Asset;
  defaultTitle: string;
  defaultCategory?: string;
  defaultDescription?: string;
  /** Thumbnails do projeto para o usuário escolher a capa da publicação (opcional). */
  thumbnails?: { id: string; url: string | null; selected?: boolean }[];
  onPublished?: () => void;
  open: boolean;
  onOpenChange: (v: boolean) => void;
}) {
  const [step, setStep] = React.useState<"form" | "preview">("form");
  const [title, setTitle] = React.useState(defaultTitle);
  const [description, setDescription] = React.useState(defaultDescription ?? "");
  const [category, setCategory] = React.useState(defaultCategory ?? "");
  const [thumb, setThumb] = React.useState<string | null>(thumbnails?.find((t) => t.selected)?.id ?? thumbnails?.[0]?.id ?? null);
  const thumbUrl = thumbnails?.find((t) => t.id === thumb)?.url;
  const [visibility, setVisibility] = React.useState<PostVisibility>("public");
  const url = useFileUrl(open ? asset.id : undefined);
  const publish = usePublish();
  const valid = title.trim().length >= 3;

  const close = (v: boolean) => {
    onOpenChange(v);
    if (!v) setStep("form");
  };

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>{step === "form" ? "Publicar na comunidade" : "Prévia da publicação"}</DialogTitle>
          <DialogDescription>
            {step === "form" ? "Seu projeto continua privado. Somente este vídeo será publicado." : "Confira como sua publicação vai aparecer."}
          </DialogDescription>
        </DialogHeader>
        {step === "form" ? (
          <div className="space-y-4">
            <PostFields {...{ title, setTitle, description, setDescription, category, setCategory, visibility, setVisibility }} />
            {!!thumbnails?.length && (
              <fieldset className="space-y-2">
                <legend className="text-sm font-medium">Thumbnail</legend>
                <div className="grid grid-cols-3 gap-2">
                  {thumbnails.map((t) => (
                    <button key={t.id} type="button" aria-pressed={thumb === t.id} onClick={() => setThumb(t.id)}
                      className={cn("aspect-video overflow-hidden rounded-lg border-2 bg-bg", thumb === t.id ? "border-brand" : "border-line")}>
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      {t.url && <img src={t.url} alt="" className="h-full w-full object-cover" />}
                    </button>
                  ))}
                </div>
              </fieldset>
            )}
          </div>
        ) : (
          <div className="overflow-hidden rounded-xl border border-line bg-card-2">
            {url.data ? (
              <video src={url.data.url} poster={thumbUrl ?? undefined} controls playsInline preload="metadata" className="max-h-80 w-full bg-black object-contain" />
            ) : (
              <div className="flex h-48 items-center justify-center text-sm text-fg-muted">Carregando prévia…</div>
            )}
            <div className="space-y-1 p-4">
              <p className="font-semibold">{title}</p>
              {description && <p className="whitespace-pre-line text-sm text-fg-muted">{description}</p>}
              <p className="flex items-center gap-1 pt-1 text-xs text-fg-muted">
                <Eye className="size-3" /> {VISIBILITY.find((o) => o.v === visibility)?.label}
              </p>
            </div>
          </div>
        )}
        <DialogFooter>
          {step === "form" ? (
            <>
              <Button variant="outline" onClick={() => close(false)}>
                Cancelar
              </Button>
              <Button disabled={!valid} onClick={() => setStep("preview")}>
                Ver prévia
              </Button>
            </>
          ) : (
            <>
              <Button variant="outline" onClick={() => setStep("form")}>
                Voltar
              </Button>
              <Button
                loading={publish.isPending}
                onClick={() =>
                  publish.mutate(
                    { project_id: projectId, asset_id: asset.id, title: title.trim(), description, category: category || null, visibility,
                      ...(thumbnails?.length ? { thumbnail_asset_id: thumb } : {}) },
                    {
                      onSuccess: () => {
                        toast.success("Publicado na comunidade!");
                        onPublished?.();
                        close(false);
                      },
                      onError: (e) => toast.error("Não foi possível publicar", e.message),
                    },
                  )
                }
              >
                Confirmar publicação
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function EditPostDialog({ post, open, onOpenChange }: { post: Post; open: boolean; onOpenChange: (v: boolean) => void }) {
  const [title, setTitle] = React.useState(post.title);
  const [description, setDescription] = React.useState(post.description);
  const [category, setCategory] = React.useState(post.category?.slug ?? "");
  const [visibility, setVisibility] = React.useState<PostVisibility>(post.visibility);
  const update = useUpdatePost();
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>Editar publicação</DialogTitle>
        </DialogHeader>
        <PostFields {...{ title, setTitle, description, setDescription, category, setCategory, visibility, setVisibility }} />
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancelar
          </Button>
          <Button
            disabled={title.trim().length < 3}
            loading={update.isPending}
            onClick={() =>
              update.mutate(
                { id: post.id, title: title.trim(), description, category: category || null, visibility },
                {
                  onSuccess: () => {
                    toast.success("Publicação atualizada");
                    onOpenChange(false);
                  },
                  onError: (e) => toast.error("Não foi possível salvar", e.message),
                },
              )
            }
          >
            Salvar
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
