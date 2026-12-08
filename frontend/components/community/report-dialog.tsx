"use client";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "@/components/ui/toast";
import { useReport } from "@/hooks/use-community";
import type { ReportReason } from "@/lib/types";

const REASONS: [ReportReason, string][] = [
  ["spam", "Spam ou propaganda"],
  ["ofensivo", "Ofensivo ou discurso de ódio"],
  ["violencia", "Violência"],
  ["sexual", "Conteúdo sexual"],
  ["direitos_autorais", "Violação de direitos autorais"],
  ["enganoso", "Enganoso"],
  ["outro", "Outro"],
];

export function ReportDialog({
  target,
  onOpenChange,
}: {
  target: { type: "post" | "comment"; id: string } | null;
  onOpenChange: (v: boolean) => void;
}) {
  const [reason, setReason] = React.useState<ReportReason>("spam");
  const [details, setDetails] = React.useState("");
  const report = useReport();
  return (
    <Dialog open={!!target} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Denunciar {target?.type === "comment" ? "comentário" : "publicação"}</DialogTitle>
          <DialogDescription>A equipe de moderação analisará a denúncia. Sua identidade não é revelada ao autor.</DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="report-reason">Motivo</Label>
            <NativeSelect id="report-reason" value={reason} onChange={(e) => setReason(e.target.value as ReportReason)}>
              {REASONS.map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </NativeSelect>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="report-details">Detalhes (opcional)</Label>
            <Textarea id="report-details" maxLength={1000} value={details} onChange={(e) => setDetails(e.target.value)} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancelar
          </Button>
          <Button
            loading={report.isPending}
            onClick={() =>
              target &&
              report.mutate(
                { target_type: target.type, target_id: target.id, reason, details: details || undefined },
                {
                  onSuccess: () => {
                    toast.success("Denúncia enviada", "Obrigado por ajudar a manter a comunidade segura.");
                    setDetails("");
                    onOpenChange(false);
                  },
                  onError: (e) => toast.error("Não foi possível enviar", e.message),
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
