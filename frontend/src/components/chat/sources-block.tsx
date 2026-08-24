"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight, FileText } from "lucide-react";
import type { Source } from "@/types/api";

/**
 * Format a retrieval score for display. The score scale depends on which
 * pipeline stage produced the final ranking (see Source.score in
 * types/api.ts): cosine similarity lands in [0, 1] and can be shown as a
 * percentage, but cross-encoder logits (reranked mode, the default) and RRF
 * fusion scores are unbounded/other scales — multiplying those by 100 used
 * to produce nonsense like "657%". Values outside [-1, 1] are shown as the
 * raw score instead of a fake percentage.
 */
function formatSourceScore(score: number): string {
  if (score >= -1 && score <= 1) {
    return `${Math.round(Math.max(0, score) * 100)}%`;
  }
  return score.toFixed(2);
}

export function SourcesBlock({
  sources,
  onOpenCitation,
}: {
  sources: Source[];
  onOpenCitation?: (source: Source, index: number) => void;
}) {
  const [expanded, setExpanded] = useState(false);

  if (sources.length === 0) return null;

  return (
    <div className="mt-3 pt-3 border-t border-border/30">
      {/* Collapsed trigger — pill row */}
      <button
        onClick={() => setExpanded(!expanded)}
        className="inline-flex items-center gap-1.5 text-xs font-medium text-source-pill-text bg-source-pill-bg border border-source-pill-border rounded-full px-3 py-1 hover:bg-source-pill-bg/80 transition-colors"
      >
        {expanded ? (
          <ChevronDown className="h-3 w-3" />
        ) : (
          <ChevronRight className="h-3 w-3" />
        )}
        {sources.length} source{sources.length > 1 ? "s" : ""}
      </button>

      {/* Expanded source cards */}
      {expanded && (
        <div className="mt-3 space-y-2 animate-slide-up">
          {sources.map((src, i) => (
            <button
              key={i}
              onClick={() => onOpenCitation?.(src, i)}
              disabled={!onOpenCitation}
              className={
                onOpenCitation
                  ? "block w-full text-left rounded-lg border border-border bg-card p-3 text-xs space-y-1.5 hover:border-primary/40 transition-colors cursor-pointer"
                  : "block w-full text-left rounded-lg border border-border bg-card p-3 text-xs space-y-1.5 hover:border-primary/20 transition-colors"
              }
            >
              <div className="flex items-center gap-2">
                <div className="flex items-center justify-center w-5 h-5 rounded bg-primary/10 shrink-0">
                  <FileText className="h-3 w-3 text-primary" />
                </div>
                <span className="font-medium truncate text-foreground">{src.document}</span>
                <span className="ml-auto shrink-0 font-mono text-[10px] font-semibold px-1.5 py-0.5 rounded bg-primary/10 text-primary">
                  {formatSourceScore(src.score)}
                </span>
              </div>
              <p className="text-muted-foreground leading-relaxed line-clamp-3 pl-7">
                {src.excerpt}
              </p>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
