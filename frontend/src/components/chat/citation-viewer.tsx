"use client";

import { useEffect, useRef } from "react";
import Link from "next/link";
import { X, FileText, Quote } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api";
import type { Chunk, Source } from "@/types/api";

export interface CitationRef {
  source: Source;
  /** 1-based marker number as it appeared in the answer text. */
  index: number;
}

interface CitationViewerProps {
  citation: CitationRef | null;
  onClose: () => void;
}

/**
 * Opens the exact retrieved chunk behind a "[Source N]" marker.
 * With exact metadata (document_id + chunk_id) it renders the document's
 * chunk flow and scrolls to / highlights the cited chunk. Legacy messages
 * without those keys fall back to showing the stored excerpt.
 */
export function CitationViewer({ citation, onClose }: CitationViewerProps) {
  const documentId = citation?.source.document_id ?? null;

  const { data: chunks, isLoading } = useQuery({
    queryKey: ["document-chunks", documentId],
    queryFn: () => apiFetch<Chunk[]>("GET", `/documents/${documentId}/chunks/`),
    enabled: documentId !== null && citation?.source.chunk_id !== undefined,
    staleTime: 60_000,
  });

  if (!citation) return null;
  const { source, index } = citation;

  return <CitationViewerInner
    source={source}
    index={index}
    chunks={chunks}
    isLoading={isLoading}
    onClose={onClose}
  />;
}

function CitationViewerInner({
  source,
  index,
  chunks,
  isLoading,
  onClose,
}: {
  source: Source;
  index: number;
  chunks?: Chunk[];
  isLoading: boolean;
  onClose: () => void;
}) {
  const activeRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    // Scroll once the chunk list has rendered.
    activeRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [chunks]);

  const hasChunks = Array.isArray(chunks) && chunks.length > 0;

  return (
    <div className="fixed inset-0 z-50">
      <div className="absolute inset-0 bg-black/25 dark:bg-black/40" onClick={onClose} />

      <aside className="absolute inset-y-0 right-0 flex w-full max-w-lg flex-col border-l border-border bg-background shadow-xl animate-slide-in-right">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <Quote className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <p className="truncate text-sm font-medium">{source.document}</p>
              <p className="text-xs text-muted-foreground">
                Cited as [Source {index}]
                {source.position !== undefined && ` · chunk position ${source.position}`}
              </p>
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

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5">
          {!hasChunks && !isLoading && (
            /* Legacy message — only the stored excerpt exists. */
            <section>
              <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">
                Retrieved excerpt
              </h3>
              <div className="rounded-lg border border-primary/30 bg-primary/5 p-4 text-sm leading-relaxed">
                {source.excerpt}
              </div>
            </section>
          )}

          {isLoading && (
            <div className="space-y-3">
              {[0, 1, 2].map((i) => (
                <div key={i} className="h-20 animate-pulse rounded-lg border border-border bg-card" />
              ))}
            </div>
          )}

          {hasChunks && (
            <div className="space-y-3">
              {chunks!.map((chunk) => {
                const active = chunk.id === source.chunk_id;
                return (
                  <div
                    key={chunk.id}
                    ref={active ? activeRef : undefined}
                    className={
                      active
                        ? "rounded-xl border border-primary/40 bg-primary/10 p-4 ring-1 ring-primary/30 transition-colors"
                        : "rounded-xl border border-border bg-card p-4"
                    }
                  >
                    <div className="mb-1.5 flex items-center gap-2">
                      <span
                        className={
                          active
                            ? "rounded bg-primary px-1.5 py-0.5 font-mono text-[10px] font-semibold text-primary-foreground"
                            : "rounded bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
                        }
                      >
                        Chunk {chunk.position + 1}/{chunks!.length}
                      </span>
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {chunk.token_count} tokens
                      </span>
                      {active && (
                        <span className="ml-auto flex items-center gap-1 text-[11px] font-medium text-primary">
                          <Quote className="h-3 w-3" /> Cited here
                        </span>
                      )}
                    </div>
                    <p className="text-sm leading-relaxed text-foreground/90">{chunk.text}</p>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Footer */}
        {source.document_id !== undefined && (
          <div className="border-t border-border p-4">
            <Link
              href={`/documents/${source.document_id}`}
              className="flex h-9 w-full items-center justify-center gap-2 rounded-lg bg-primary-strong text-sm font-medium text-primary-foreground transition-colors hover:bg-primary-strong/90"
            >
              <FileText className="h-4 w-4" />
              Open full document view
            </Link>
          </div>
        )}
      </aside>
    </div>
  );
}
