"use client";
import * as React from "react";
import { Megaphone } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { useAdminAnnouncement } from "@/hooks/use-admin";

export default function AdminAnnouncementsPage() {
  const send = useAdminAnnouncement();
  const [title, setTitle] = React.useState("");
  const [body, setBody] = React.useState("");
  const [link, setLink] = React.useState("");
  const [confirm, setConfirm] = React.useState(false);
  const linkInvalid = !!link && !(link.startsWith("/") && !link.startsWith("//"));
  const valid = title.trim().length >= 3 && !linkInvalid;

  return (
    <div className="max-w-2xl">
      <PageHeader title="Avisos" description="Envie um comunicado para todos os usuários ativos." />
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Megaphone className="size-5 text-brand-light" /> Novo aviso
          </CardTitle>
          <CardDescription>Chega em tempo real no sino de notificações. Avisos não podem ser desativados pelos usuários: use com moderação.</CardDescription>
        </CardHeader>
        <CardContent>
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              if (valid) setConfirm(true);
            }}
          >
            <div className="space-y-1.5">
              <Label htmlFor="title">Título</Label>
              <Input id="title" value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder="Manutenção programada" />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="body">Mensagem</Label>
              <Textarea id="body" value={body} maxLength={1000} rows={4} onChange={(e) => setBody(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="link">Link interno (opcional)</Label>
              <Input id="link" value={link} maxLength={300} onChange={(e) => setLink(e.target.value)} placeholder="/app/creditos" />
              {linkInvalid && <p className="text-xs text-red-300">Use um caminho interno começando com /.</p>}
            </div>
            <ErrorAlert error={send.error} />
            <Button type="submit" disabled={!valid}>Enviar aviso</Button>
          </form>
        </CardContent>
      </Card>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title="Enviar aviso para todos?"
        description={`"${title.trim()}" será enviado a todos os usuários ativos. Essa ação não pode ser desfeita.`}
        confirmLabel="Enviar"
        loading={send.isPending}
        onConfirm={() =>
          send.mutate(
            { title: title.trim(), body: body.trim(), link: link.trim() || null },
            {
              onSuccess: (r) => {
                toast.success("Aviso enviado", `${r.recipients} usuários notificados.`);
                setConfirm(false);
                setTitle("");
                setBody("");
                setLink("");
              },
              onError: () => setConfirm(false),
            },
          )
        }
      />
    </div>
  );
}
