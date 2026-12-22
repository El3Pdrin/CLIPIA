"use client";
import * as React from "react";
import { CheckCircle2, Copy, ExternalLink, FlaskConical, Loader2, QrCode } from "lucide-react";
import { BillingFields, documentOk } from "@/components/credits/billing-fields";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { PackagesGrid } from "@/components/packages-grid";
import { PaymentStatusBadge } from "@/components/status-badge";
import { ErrorAlert } from "@/components/api-error";
import { toast } from "@/components/ui/toast";
import { invalidateBalance, useBillingProfile, useCheckout, useMockApprove, usePackages, usePayment } from "@/hooks/use-credits";
import { newIdempotencyKey } from "@/lib/api";
import { FALLBACK_PACKAGES } from "@/lib/constants";
import { formatBRL, formatCredits } from "@/lib/format";
import type { PayMethod, Payment } from "@/lib/types";

function PaymentView({ initial, onClose }: { initial: Payment; onClose: () => void }) {
  const qc = useQueryClient();
  const { data } = usePayment(initial.id);
  const payment = data ?? initial;
  const mock = useMockApprove();
  const approved = payment.status === "approved";
  const wasApproved = React.useRef(approved);

  React.useEffect(() => {
    if (approved && !wasApproved.current) {
      wasApproved.current = true;
      invalidateBalance(qc);
      toast.success("Pagamento aprovado!", `${formatCredits(payment.credits)} ${payment.credits === 1 ? "adicionado" : "adicionados"}.`);
    }
  }, [approved, payment.credits, qc]);

  const isMock = payment.is_test || payment.provider === "mock";
  const copy = async () => {
    if (!payment.pix_qr_code) return;
    try {
      await navigator.clipboard.writeText(payment.pix_qr_code);
      toast.success("Código Pix copiado.");
    } catch {
      toast.error("Não foi possível copiar. Selecione e copie manualmente.");
    }
  };

  return (
    <Card className="p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-[19px] font-semibold tracking-tight">
            Pagamento {payment.method === "pix" ? "via Pix" : payment.method === "boleto" ? "por boleto" : "com cartão"}
          </h2>
          <p className="text-sm text-fg-muted">
            {formatCredits(payment.credits)} · {formatBRL(payment.amount_cents)}
          </p>
        </div>
        <PaymentStatusBadge status={payment.status} />
      </div>

      {approved ? (
        <div className="mt-6 flex flex-col items-center gap-3 py-6 text-center">
          <CheckCircle2 className="size-12 text-emerald-400" />
          <p className="font-medium">Pagamento aprovado! Seus créditos já estão disponíveis.</p>
          <Button variant="secondary" onClick={onClose}>
            Fazer nova compra
          </Button>
        </div>
      ) : (
        <div className="mt-6 flex flex-col gap-4">
          {payment.method === "pix" && (
            <div className="grid gap-6 md:grid-cols-[220px_1fr]">
              <div className="flex aspect-square items-center justify-center rounded-2xl bg-white p-3">
                {payment.pix_qr_code_base64 ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={payment.pix_qr_code_base64.startsWith("data:") ? payment.pix_qr_code_base64 : `data:image/png;base64,${payment.pix_qr_code_base64}`}
                    alt="QR Code Pix"
                    className="size-full object-contain"
                  />
                ) : (
                  <QrCode className="size-16 text-black/40" />
                )}
              </div>
              <div className="flex flex-col gap-3">
                {payment.pix_qr_code ? (
                  <p className="text-sm text-fg-muted">Escaneie o QR Code no app do seu banco ou use o Pix copia e cola:</p>
                ) : (
                  <p className="flex flex-wrap items-center gap-1.5 text-sm text-fg-muted">
                    <Loader2 className="size-4 animate-spin" /> Sua cobrança foi criada e o QR Code está sendo gerado.
                    {payment.checkout_url && (
                      <a href={payment.checkout_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-brand underline">
                        Pagar pela página segura <ExternalLink className="size-3.5" />
                      </a>
                    )}
                  </p>
                )}
                <textarea
                  readOnly
                  aria-label="Pix copia e cola"
                  value={payment.pix_qr_code ?? ""}
                  className="h-24 w-full resize-none rounded-xl border border-line bg-bg2 p-3 font-mono text-xs text-fg-muted"
                />
                <Button variant="secondary" onClick={copy} disabled={!payment.pix_qr_code} className="self-start">
                  <Copy /> Copiar código
                </Button>
              </div>
            </div>
          )}
          {(payment.method === "card" || payment.method === "boleto") && (payment.bank_slip_url || payment.checkout_url) && (
            <div className="flex flex-col gap-3">
              <p className="text-sm text-fg-muted">
                {payment.method === "boleto"
                  ? "Pague o boleto até o vencimento. Os créditos entram quando o pagamento for confirmado (até 3 dias úteis)."
                  : "Conclua o pagamento na página segura do Asaas. Esta tela atualiza automaticamente."}
              </p>
              <Button asChild className="self-start">
                <a href={(payment.method === "boleto" ? payment.bank_slip_url : null) ?? payment.checkout_url ?? "#"} target="_blank" rel="noopener noreferrer">
                  <ExternalLink /> {payment.method === "boleto" ? "Abrir boleto" : "Abrir página de pagamento"}
                </a>
              </Button>
            </div>
          )}
          <p className="flex items-center gap-2 text-sm text-fg-muted">
            <Loader2 className="size-4 animate-spin" /> Aguardando confirmação do pagamento…
          </p>
          {isMock && (
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4">
              <p className="flex items-center gap-2 text-sm text-amber-200">
                <FlaskConical className="size-4" /> Pagamento de teste ({payment.provider === "asaas" ? "Asaas Sandbox, sem dinheiro real" : "provedor simulado"})
              </p>
              <Button variant="secondary" size="sm" className="mt-3" loading={mock.isPending} onClick={() => mock.mutate(payment.id)}>
                Simular pagamento {payment.provider === "asaas" ? "(Sandbox)" : "(teste)"}
              </Button>
              {mock.error && <ErrorAlert error={mock.error} className="mt-3" />}
            </div>
          )}
          <Button variant="ghost" className="self-start" onClick={onClose}>
            Cancelar e voltar
          </Button>
        </div>
      )}
    </Card>
  );
}

export function CheckoutPanel() {
  const packages = usePackages();
  const checkout = useCheckout();
  const [selected, setSelected] = React.useState<string | null>(null);
  const profile = useBillingProfile();
  const [method, setMethod] = React.useState<PayMethod>("pix");
  const [doc, setDoc] = React.useState("");
  const needDoc = !!profile.data?.document_required;
  const [payment, setPayment] = React.useState<Payment | null>(null);
  const keyRef = React.useRef<{ sig: string; key: string } | null>(null);

  const pkgs = packages.data?.length ? packages.data : packages.isError ? FALLBACK_PACKAGES : [];
  const pkg = pkgs.find((p) => p.id === selected);

  const pay = async () => {
    if (!selected) return;
    const sig = `${selected}:${method}`;
    if (!keyRef.current || keyRef.current.sig !== sig) keyRef.current = { sig, key: newIdempotencyKey() };
    try {
      const p = await checkout.mutateAsync({
        package_id: selected,
        method,
        idempotencyKey: keyRef.current.key,
        cpf_cnpj: needDoc ? doc : undefined,
      });
      keyRef.current = null;
      setPayment(p);
      const url = p.method === "boleto" ? (p.bank_slip_url ?? p.checkout_url) : p.method === "card" ? p.checkout_url : null;
      if (url) window.open(url, "_blank", "noopener,noreferrer");
    } catch {
      /* ErrorAlert */
    }
  };

  if (payment) return <PaymentView initial={payment} onClose={() => setPayment(null)} />;

  return (
    <div className="flex flex-col gap-6">
      {packages.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-72" />
          ))}
        </div>
      ) : (
        <PackagesGrid packages={pkgs} selectedId={selected} onSelect={(p) => setSelected(p.id)} actionLabel="Selecionar" />
      )}
      <Card className="flex flex-col gap-4 p-6">
        <p className="font-medium">Forma de pagamento</p>
        <BillingFields profile={profile.data} method={method} onMethod={setMethod} document={doc} onDocument={setDoc} />
        {checkout.error && <ErrorAlert error={checkout.error} />}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-fg-muted">
            {pkg ? (
              <>
                Total: <span className="font-semibold text-fg">{formatBRL(pkg.price_cents)}</span> · {formatCredits(pkg.credits)}
              </>
            ) : (
              "Selecione um pacote acima."
            )}
          </p>
          <Button size="lg" disabled={!selected || (needDoc && !documentOk(doc))} loading={checkout.isPending} onClick={pay}>
            {method === "pix" ? "Gerar Pix" : method === "boleto" ? "Gerar boleto" : "Pagar com cartão"}
          </Button>
        </div>
      </Card>
    </div>
  );
}
