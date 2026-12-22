"use client";
import * as React from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ImagePlus, Pencil, Plus, Trash2, Users } from "lucide-react";
import Link from "next/link";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { FieldError, Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorAlert, errorMessage } from "@/components/api-error";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { toast } from "@/components/ui/toast";
import { useCharacterReference, useCharacters, useDeleteCharacter, useSaveCharacter } from "@/hooks/use-misc";
import type { Character } from "@/lib/types";

const schema = z.object({
  name: z.string().trim().min(1, "Informe o nome").max(80),
  description: z.string().max(2000),
  visual_traits: z.string().max(2000),
  voice: z.string().max(60),
});
type Values = z.infer<typeof schema>;

function CharacterForm({ initial, onDone }: { initial: Character | null; onDone: () => void }) {
  const save = useSaveCharacter();
  const { register, handleSubmit, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: initial?.name ?? "",
      description: initial?.description ?? "",
      visual_traits: initial?.visual_traits ?? "",
      voice: initial?.voice ?? "",
    },
  });
  const onSubmit = handleSubmit(async (v) => {
    try {
      await save.mutateAsync({ id: initial?.id, body: { ...v, voice: v.voice.trim() || null } });
      toast.success(initial ? "Personagem atualizado." : "Personagem criado.");
      onDone();
    } catch {
      /* ErrorAlert */
    }
  });
  return (
    <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
      <div className="flex flex-col gap-2">
        <Label htmlFor="char-name">Nome</Label>
        <Input id="char-name" {...register("name")} />
        <FieldError message={formState.errors.name?.message} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="char-desc">Descrição / personalidade</Label>
        <Textarea id="char-desc" rows={3} {...register("description")} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="char-traits">Características visuais</Label>
        <Textarea id="char-traits" rows={3} placeholder="Ex.: cabelo ruivo curto, jaqueta de couro, olhos verdes" {...register("visual_traits")} />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="char-voice">Voz (opcional)</Label>
        <Input id="char-voice" placeholder="Ex.: feminina, calma" {...register("voice")} />
      </div>
      {save.error && <ErrorAlert error={save.error} />}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onDone}>
          Cancelar
        </Button>
        <Button type="submit" loading={save.isPending}>
          Salvar
        </Button>
      </DialogFooter>
    </form>
  );
}

function ReferenceImage({ character, children }: { character: Character; children: React.ReactNode }) {
  const ref = React.useRef<HTMLInputElement>(null);
  const mut = useCharacterReference();
  const send = (file: File | null) =>
    mut.mutate(
      { id: character.id, file },
      {
        onSuccess: () => toast.success(file ? "Imagem de referência salva." : "Imagem de referência removida."),
        onError: (e) => toast.error(errorMessage(e)),
      },
    );
  return (
    <>
      <div className="flex aspect-[4/3] w-full items-center justify-center overflow-hidden bg-gradient-to-br from-card-2 to-bg-alt">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {character.reference_url ? <img src={character.reference_url} alt={`Referência de ${character.name}`} className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-[1.04]" /> : <span aria-hidden className="text-7xl font-semibold tracking-tight text-line">{character.name.slice(0, 1).toUpperCase()}</span>}
      </div>
      <input
        ref={ref}
        type="file"
        accept="image/png,image/jpeg,image/webp"
        hidden
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) send(f);
          e.target.value = "";
        }}
      />
      <div className="flex flex-1 flex-col gap-3 p-5">
      {children}
      <div className="mt-auto flex flex-wrap items-center gap-x-3 gap-y-2 pt-1">
        <Button type="button" variant="outline" size="sm" loading={mut.isPending} onClick={() => ref.current?.click()}>
          <ImagePlus /> {character.reference_url ? "Trocar referência" : "Enviar referência"}
        </Button>
        {character.reference_url ? (
          <button type="button" className="text-xs text-fg-muted hover:text-fg" disabled={mut.isPending} onClick={() => send(null)}>
            Remover
          </button>
        ) : (
          <p className="text-xs text-fg-muted">Foto ou arte do personagem: a IA mantém a aparência em todas as cenas.</p>
        )}
      </div>
      </div>
    </>
  );
}

export default function CharactersPage() {
  const list = useCharacters();
  const del = useDeleteCharacter();
  const [editing, setEditing] = React.useState<Character | null | "new">(null);
  const [target, setTarget] = React.useState<Character | null>(null);
  return (
    <div>
      <PageHeader
        title="Personagens"
        description="Personagens recorrentes mantêm aparência e voz consistentes entre as cenas dos seus vídeos."
        actions={
          <Button onClick={() => setEditing("new")}>
            <Plus /> Novo personagem
          </Button>
        }
      />
      <div className="mb-6 flex flex-col gap-3 rounded-2xl border border-brand/20 bg-card p-4 text-sm sm:flex-row sm:items-center sm:justify-between">
        <p className="text-fg-muted"><span className="font-medium text-fg">Reutilize seus personagens</span> ao criar vídeos: selecione-os na etapa de personagens.</p>
        <div className="flex flex-wrap gap-2">
          <Button asChild size="sm" variant="secondary"><Link href="/app/stories">AI Video 3D</Link></Button>
          <Button asChild size="sm" variant="secondary"><Link href="/app/youtube/produzir?nova=1">Estúdio YouTube</Link></Button>
        </div>
      </div>
      <p className="mb-6 text-xs text-fg-muted">
        Imagens de referência: envie apenas imagens que você tem direito de usar. Para fotos de pessoas reais, tenha a autorização delas.
      </p>
      {list.error && <ErrorAlert error={list.error} />}
      {list.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-80" />
          ))}
        </div>
      ) : list.data?.length ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {list.data.map((c) => (
            <Card key={c.id} className="group flex flex-col overflow-hidden border-line-soft">
              <ReferenceImage character={c}>
              <div className="flex items-center gap-1">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[17px] font-semibold tracking-tight">{c.name}</p>
                  {c.voice && <p className="text-xs text-fg-muted">Voz: {c.voice}</p>}
                </div>
                <Button variant="ghost" size="icon" className="size-8" onClick={() => setEditing(c)} aria-label={`Editar ${c.name}`}>
                  <Pencil />
                </Button>
                <Button variant="ghost" size="icon" className="size-8" onClick={() => setTarget(c)} aria-label={`Excluir ${c.name}`}>
                  <Trash2 />
                </Button>
              </div>
              {c.description && <p className="line-clamp-3 text-sm text-fg-muted">{c.description}</p>}
              {c.visual_traits && <p className="line-clamp-2 text-xs text-fg-subtle">{c.visual_traits}</p>}
              </ReferenceImage>
            </Card>
          ))}
        </div>
      ) : (
        !list.error && (
          <EmptyState
            icon={Users}
            title="Nenhum personagem ainda"
            description="Personagens ajudam a IA a manter aparência e voz consistentes entre cenas."
            action={
              <Button onClick={() => setEditing("new")}>
                <Plus /> Criar personagem
              </Button>
            }
          />
        )
      )}
      <Dialog open={editing !== null} onOpenChange={(v) => !v && setEditing(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editing === "new" ? "Novo personagem" : "Editar personagem"}</DialogTitle>
          </DialogHeader>
          {editing !== null && <CharacterForm initial={editing === "new" ? null : editing} onDone={() => setEditing(null)} />}
        </DialogContent>
      </Dialog>
      <ConfirmDialog
        open={!!target}
        onOpenChange={(v) => !v && setTarget(null)}
        title="Excluir personagem?"
        description={target ? `"${target.name}" será removido da biblioteca.` : undefined}
        confirmLabel="Excluir"
        destructive
        loading={del.isPending}
        onConfirm={() => target && del.mutate(target.id, { onSuccess: () => setTarget(null), onError: (e) => toast.error("Erro ao excluir", e.message) })}
      />
    </div>
  );
}
