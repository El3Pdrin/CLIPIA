"use client";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { useReportMessage, useRoomAdmin } from "@/hooks/use-chat";
import type { ChatMessage, ChatRoom } from "@/lib/types";
import { cn } from "@/lib/utils";
import { RoomIcon } from "./room-icon";

const REASONS: [string, string][] = [
  ["spam", "Spam"],
  ["ofensivo", "Ofensivo ou discurso de ódio"],
  ["assedio", "Assédio"],
  ["violencia", "Violência"],
  ["sexual", "Conteúdo sexual"],
  ["golpe", "Golpe ou fraude"],
  ["outro", "Outro"],
];

export function ReportMessageDialog({ message, onClose }: { message: ChatMessage | null; onClose: () => void }) {
  const [reason, setReason] = React.useState("spam");
  const [details, setDetails] = React.useState("");
  const report = useReportMessage();
  return (
    <Dialog open={!!message} onOpenChange={(v) => !v && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Denunciar mensagem</DialogTitle>
          <DialogDescription>A moderação analisará a mensagem de {message?.author.name}. O autor não saberá quem denunciou.</DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="chat-report-reason">Motivo</Label>
            <NativeSelect id="chat-report-reason" value={reason} onChange={(e) => setReason(e.target.value)}>
              {REASONS.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </NativeSelect>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="chat-report-details">Detalhes (opcional)</Label>
            <Textarea id="chat-report-details" maxLength={1000} value={details} onChange={(e) => setDetails(e.target.value)} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancelar
          </Button>
          <Button
            loading={report.isPending}
            onClick={() =>
              message &&
              report.mutate(
                { id: message.id, reason, details: details || undefined },
                {
                  onSuccess: () => {
                    toast.success("Denúncia enviada");
                    setDetails("");
                    onClose();
                  },
                  onError: (e) => toast.error("Não foi possível denunciar", e.message),
                },
              )
            }
          >
            Enviar denúncia
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Criar/editar/arquivar/remover salas — visível apenas para administradores (o backend também exige admin). */
export function RoomAdminDialog({
  room,
  open,
  icons,
  onOpenChange,
}: {
  room: ChatRoom | null;
  open: boolean;
  icons: string[];
  onOpenChange: (v: boolean) => void;
}) {
  const [name, setName] = React.useState(room?.name ?? "");
  const [description, setDescription] = React.useState(room?.description ?? "");
  const [icon, setIcon] = React.useState(room?.icon ?? "message-circle");
  const [access, setAccess] = React.useState<string>(room?.access ?? "public");
  const [confirm, setConfirm] = React.useState(false);
  const admin = useRoomAdmin();
  const done = (msg: string) => () => {
    toast.success(msg);
    onOpenChange(false);
  };
  const fail = (e: Error) => toast.error("Não foi possível salvar", e.message);
  return (
    <>
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{room ? "Editar sala" : "Nova sala"}</DialogTitle>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="room-name">Nome</Label>
              <Input id="room-name" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="room-desc">Descrição</Label>
              <Textarea id="room-desc" value={description} maxLength={300} rows={2} onChange={(e) => setDescription(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <span className="text-sm font-medium">Ícone</span>
              <div className="flex flex-wrap gap-1.5">
                {icons.map((i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => setIcon(i)}
                    aria-pressed={icon === i}
                    aria-label={i}
                    className={cn("rounded-lg border p-2", icon === i ? "border-brand bg-brand/15" : "border-line hover:bg-card-2")}
                  >
                    <RoomIcon name={i} className="size-4" />
                  </button>
                ))}
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="room-access">Acesso</Label>
              <NativeSelect id="room-access" value={access} onChange={(e) => setAccess(e.target.value)}>
                <option value="public">Todos podem enviar mensagens</option>
                <option value="readonly">Somente administradores enviam (avisos)</option>
              </NativeSelect>
            </div>
          </div>
          <DialogFooter className="flex-wrap gap-2">
            {room && (
              <>
                <Button variant="destructive" onClick={() => setConfirm(true)}>
                  Remover
                </Button>
                <Button
                  variant="secondary"
                  loading={admin.isPending}
                  onClick={() =>
                    admin.mutate({ id: room.id, data: { is_archived: !room.is_archived } }, { onSuccess: done(room.is_archived ? "Sala reativada" : "Sala arquivada"), onError: fail })
                  }
                >
                  {room.is_archived ? "Reativar" : "Arquivar"}
                </Button>
              </>
            )}
            <Button
              disabled={name.trim().length < 2}
              loading={admin.isPending}
              onClick={() =>
                admin.mutate(
                  { id: room?.id, data: { name: name.trim(), description: description.trim(), icon, access } },
                  { onSuccess: done(room ? "Sala atualizada" : "Sala criada"), onError: fail },
                )
              }
            >
              Salvar
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      {room && (
        <ConfirmDialog
          open={confirm}
          onOpenChange={setConfirm}
          title="Remover sala?"
          description={`"${room.name}" deixará de aparecer para todos. O histórico é mantido para auditoria.`}
          confirmLabel="Remover sala"
          destructive
          loading={admin.isPending}
          onConfirm={() =>
            admin.mutate(
              { id: room.id, remove: true },
              {
                onSuccess: () => {
                  setConfirm(false);
                  done("Sala removida")();
                },
                onError: fail,
              },
            )
          }
        />
      )}
    </>
  );
}
