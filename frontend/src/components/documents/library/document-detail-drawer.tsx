"use client";

import Link from "next/link";
import { X, FileText, AlertTriangle } from "lucide-react";
import { FileTypeIcon, FILE_TYPE_LABELS } from "@/components/documents/file-icon";
import { StatusBadge } from "@/components/documents/status-badge";
import { useDocument } from "@/hooks/use-documents";
import { formatDate } from "./grouping";
import type { DocumentListItem } from "@/types/api";

interface DocumentDetailDrawerProps {
  doc: DocumentListItem | null;
  onClose: () => void;
}

export function DocumentDetailDrawer({ doc, onClose }: DocumentDetailDrawerProps) {
  // Detail endpoint carries error_message (absent from the list serializer).
  const { data: full } = useDocument(doc?.id ?? null);
  if (!doc) return null;
  const typeLabel = FILE_TYPE_LABELS[doc.file_type] ?? doc.file_type.toUpperCase();
  const errorMessage = doc.status === "error"
    ? full?.error_message ?? null
    : null;

  return (
    <div className="fixed inset-0 z-50">
      <div
        className="absolute inset-0 bg-black/25 dark:bg-black/40"
        onClick={onClose}
      />

      <aside className="absolute inset-y-0 right-0 flex w-full max-w-md flex-col border-l border-border bg-background shadow-xl animate-slide-in-right">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-border bg-[var(--tint)]">
              <FileTypeIcon type={doc.file_type} className="h-5 w-5 text-muted-foreground" />
            </div>
            <div className="min-w-0">
              <p className="truncate text-sm font-medium">{doc.title}</p>
              <StatusBadge status={doc.status} />
            </div>
          </div>
          <button
            onClick={onClose}
            title="Close"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-muted-foreground hover:bg-accent/60 hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-6 overflow-y-auto p-5">
          {/* Extracted metadata */}
          <section>
            <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">
              Metadata
            </h3>
            <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-border bg-border">
              {[
                ["Type", typeLabel],
                ["Chunks", String(doc.chunk_count)],
                ["Uploaded", formatDate(doc.created_at)],
                ["Document ID", `#${doc.id}`],
              ].map(([label, value]) => (
                <div key={label} className="bg-card px-3 py-2.5">
                  <dt className="text-[11px] text-muted-foreground">{label}</dt>
                  <dd className="mt-0.5 truncate text-sm">{value}</dd>
                </div>
              ))}
            </dl>
          </section>

          {/* Processing log (error details when ingestion failed) */}
          {doc.status === "error" && (
            <section>
              <h3 className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">
                <AlertTriangle className="h-3.5 w-3.5 text-status-error" />
                Processing log
              </h3>
              <div className="rounded-lg border border-status-error/30 bg-status-error/5 p-3 text-xs leading-relaxed text-status-error">
                {/* Extension point: stream full per-stage ingestion logs here */}
                {errorMessage || "Ingestion failed without a recorded error message."}
              </div>
            </section>
          )}

          {/* Chunk preview — extension point */}
          <section>
            <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">
              Chunk preview
            </h3>
            <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-border p-8 text-center">
              <FileText className="mb-2 h-5 w-5 text-muted-foreground/50" />
              <p className="max-w-xs text-xs leading-relaxed text-muted-foreground">
                Chunk preview will render here once the chunks endpoint is wired up.
              </p>
            </div>
          </section>
        </div>

        {/* Footer */}
        <div className="border-t border-border p-4">
          <Link
            href={`/documents/${doc.id}`}
            className="flex h-9 w-full items-center justify-center rounded-lg bg-primary-strong text-sm font-medium text-primary-foreground transition-colors hover:bg-primary-strong/90"
          >
            Open full document view
          </Link>
        </div>
      </aside>
    </div>
  );
}
