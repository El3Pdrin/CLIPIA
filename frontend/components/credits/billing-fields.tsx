"use client";
/** Forma de pagamento + CPF/CNPJ (somente no primeiro pagamento; enviado ao gateway e não armazenado no CLIPIA). */
import { Barcode, CreditCard, QrCode } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { BillingProfile, PayMethod } from "@/lib/types";
import { cn } from "@/lib/utils";

const OPTIONS: Record<PayMethod, { icon: typeof QrCode; t: string; d: string }> = {
  pix: { icon: QrCode, t: "Pix", d: "Aprovação em instantes" },
  card: { icon: CreditCard, t: "Cartão de crédito", d: "Página segura de pagamento" },
  boleto: { icon: Barcode, t: "Boleto", d: "Compensação em até 3 dias úteis" },
};

export function maskDocument(v: string) {
  const d = v.replace(/\D/g, "").slice(0, 14);
  if (d.length <= 11)
    return d.replace(/(\d{3})(\d)/, "$1.$2").replace(/(\d{3})(\d)/, "$1.$2").replace(/(\d{3})(\d{1,2})$/, "$1-$2");
  return d.replace(/^(\d{2})(\d)/, "$1.$2").replace(/^(\d{2})\.(\d{3})(\d)/, "$1.$2.$3").replace(/\.(\d{3})(\d)/, ".$1/$2").replace(/(\d{4})(\d)/, "$1-$2");
}

export function documentOk(v: string) {
  const n = v.replace(/\D/g, "").length;
  return n === 11 || n === 14;
}

export function BillingFields({
  profile,
  method,
  onMethod,
  document,
  onDocument,
}: {
  profile: BillingProfile | undefined;
  method: PayMethod;
  onMethod: (m: PayMethod) => void;
  document: string;
  onDocument: (v: string) => void;
}) {
  const methods = profile?.methods ?? ["pix", "card"];
  return (
    <div className="flex flex-col gap-4">
      <div className={cn("grid gap-3", methods.length > 2 ? "sm:grid-cols-3" : "sm:grid-cols-2")} role="radiogroup" aria-label="Forma de pagamento">
        {methods.map((v) => {
          const m = OPTIONS[v];
          return (
            <button
              key={v}
              type="button"
              role="radio"
              aria-checked={method === v}
              onClick={() => onMethod(v)}
              className={cn(
                "flex items-center gap-3 rounded-xl border p-4 text-left transition-colors",
                method === v ? "border-brand bg-brand/15" : "border-line bg-bg2 hover:border-brand/40",
              )}
            >
              <m.icon className="size-5 text-brand-light" />
              <span>
                <span className="block font-medium">{m.t}</span>
                <span className="block text-xs text-fg-muted">{m.d}</span>
              </span>
            </button>
          );
        })}
      </div>
      {profile?.document_required ? (
        <div className="max-w-sm space-y-1.5">
          <Label htmlFor="cpf-cnpj">CPF ou CNPJ do pagador</Label>
          <Input
            id="cpf-cnpj"
            inputMode="numeric"
            autoComplete="off"
            placeholder="000.000.000-00"
            value={document}
            onChange={(e) => onDocument(maskDocument(e.target.value))}
          />
          <p className="text-xs text-fg-muted">Exigido pelo Asaas no primeiro pagamento. Enviado direto ao gateway; não guardamos o número.</p>
        </div>
      ) : (
        profile?.document_last4 && <p className="text-xs text-fg-muted">Pagador cadastrado: documento final {profile.document_last4}.</p>
      )}
    </div>
  );
}
