import { cn } from "@/lib/utils";
import type { DocumentListItem } from "@/types/api";

type DocStatus = DocumentListItem["status"];

const DOT_COLOR: Record<DocStatus, string> = {
  pending: "bg-status-processing",
  processing: "bg-status-processing animate-pulse",
  ready: "bg-status-ready",
  error: "bg-status-error",
};

const LABEL: Record<DocStatus, string> = {
  pending: "Processing",
  processing: "Processing",
  ready: "Ready",
  error: "Error",
};

export function StatusDot({ status, className }: { status: DocStatus; className?: string }) {
  return (
    <span
      className={cn("h-1.5 w-1.5 rounded-full shrink-0", DOT_COLOR[status], className)}
    />
  );
}

export function StatusBadge({ status }: { status: DocStatus }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <StatusDot status={status} />
      <span
        className={cn(
          "text-[11px] font-medium",
          status === "ready" && "text-status-ready",
          (status === "pending" || status === "processing") && "text-status-processing",
          status === "error" && "text-status-error"
        )}
      >
        {LABEL[status]}
      </span>
    </span>
  );
}
