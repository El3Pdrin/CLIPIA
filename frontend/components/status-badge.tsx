import { Badge, type BadgeProps } from "@/components/ui/badge";
import { JOB_STATUS_LABEL, PAYMENT_STATUS_LABEL, PROJECT_STATUS_LABEL, REFUND_STATUS_LABEL } from "@/lib/constants";

type V = BadgeProps["variant"];

const jobVariant: Record<string, V> = { queued: "secondary", running: "info", succeeded: "success", failed: "destructive", cancelled: "secondary" };
const payVariant: Record<string, V> = { pending: "warning", approved: "success", rejected: "destructive", refunded: "secondary" };
const refundVariant: Record<string, V> = { pending: "warning", refunded: "success", denied: "destructive" };

export function JobStatusBadge({ status }: { status: string }) {
  return <Badge variant={jobVariant[status] ?? "secondary"}>{JOB_STATUS_LABEL[status] ?? status}</Badge>;
}
export function PaymentStatusBadge({ status }: { status: string }) {
  return <Badge variant={payVariant[status] ?? "secondary"}>{PAYMENT_STATUS_LABEL[status] ?? status}</Badge>;
}
export function RefundBadge({ status }: { status: string }) {
  if (!status || status === "none") return <span className="text-fg-muted">—</span>;
  return <Badge variant={refundVariant[status] ?? "secondary"}>{REFUND_STATUS_LABEL[status] ?? status}</Badge>;
}
export function ProjectStatusBadge({ status }: { status: string }) {
  const v: V = status === "failed" ? "destructive" : ["ready", "completed"].includes(status) ? "success" : status === "draft" ? "secondary" : "info";
  return <Badge variant={v}>{PROJECT_STATUS_LABEL[status] ?? status}</Badge>;
}
