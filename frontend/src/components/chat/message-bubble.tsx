"use client";

import { useState } from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";
import type { Source } from "@/types/api";
import { SourcesBlock } from "./sources-block";
import { CitationViewer, type CitationRef } from "./citation-viewer";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import { Copy, Check, RotateCcw, AlertTriangle } from "lucide-react";
import { Button } from "@/components/ui/button";

interface MessageBubbleProps {
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  isStreaming?: boolean;
  onRelaunch?: () => void;
}

/**
 * Rewrite "[Source N]" markers into internal anchors so react-markdown keeps
 * surrounding formatting intact; the custom `a` override renders them as
 * clickable chips. A partially-streamed marker ("[Source") simply stays
 * literal until its closing bracket arrives.
 */
function linkifyCitations(content: string): string {
  return content.replace(/\[Source (\d+)\]/g, "[Source $1](#cite-$1)");
}

export function MessageBubble({
  role,
  content,
  sources,
  isStreaming,
  onRelaunch,
}: MessageBubbleProps) {
  const isUser = role === "user";
  const [copied, setCopied] = useState(false);
  const [citation, setCitation] = useState<CitationRef | null>(null);
  const isInterrupted = content.includes("[Query was interrupted]");

  const openCitation = (n: number) => {
    const source = sources[n - 1];
    if (source) setCitation({ source, index: n });
  };

  const handleCopy = () => {
    navigator.clipboard.writeText(content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className={cn("animate-fade-in py-3 group", isUser ? "flex justify-end" : "")}>
      <div
        className={cn(
          "relative",
          isUser
            ? "max-w-[80%] bg-user-bubble text-user-bubble-text rounded-xl px-4 py-3"
            : "px-1 py-1 w-full"
        )}
      >
        {/* Action buttons — copy and relaunch */}
        {!isStreaming && (
          <div className="absolute -top-3 right-2 opacity-0 group-hover:opacity-100 transition-opacity flex items-center gap-1 bg-card border border-border rounded-full p-0.5 shadow-sm z-10">
            {!isUser && (
              <button
                onClick={handleCopy}
                className="h-7 w-7 rounded-full flex items-center justify-center hover:bg-accent text-muted-foreground transition-colors"
                title="Copy content"
              >
                {copied ? <Check className="h-3.5 w-3.5 text-status-ready" /> : <Copy className="h-3.5 w-3.5" />}
              </button>
            )}

            {onRelaunch && (
              <button
                onClick={onRelaunch}
                className="h-7 w-7 rounded-full flex items-center justify-center hover:bg-accent text-muted-foreground transition-colors"
                title="Re-launch query"
              >
                <RotateCcw className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        )}

        {isUser ? (
          <div className="text-[15px] whitespace-pre-wrap break-words leading-relaxed">{content}</div>
        ) : (
          <div className="prose prose-sm dark:prose-invert max-w-none break-words text-[15px] leading-[1.7] prose-p:my-1.5 prose-pre:my-2 prose-ul:my-1.5 prose-ol:my-1.5 prose-li:my-0.5 prose-headings:my-2.5 prose-headings:font-medium prose-a:text-primary hover:prose-a:underline prose-code:before:content-none prose-code:after:content-none">
            <Markdown
              remarkPlugins={[remarkGfm]}
              rehypePlugins={[rehypeHighlight]}
              components={{
                a: ({ href, children }) => {
                  const match = /^#cite-(\d+)$/.exec(href ?? "");
                  if (!match) {
                    return <Link href={href ?? "#"}>{children}</Link>;
                  }
                  const n = Number(match[1]);
                  return (
                    <button
                      onClick={() => openCitation(n)}
                      title={sources[n - 1]?.document ?? `Source ${n}`}
                      className="inline-flex items-center gap-0.5 mx-0.5 -translate-y-0.5 rounded-md border border-source-pill-border bg-source-pill-bg px-1.5 py-px align-middle text-[11px] font-semibold text-source-pill-text transition-colors hover:bg-primary/20 cursor-pointer"
                    >
                      {n}
                    </button>
                  );
                },
              }}
            >
              {isUser ? content : linkifyCitations(content)}
            </Markdown>
          </div>
        )}

        {/* Interrupted Query Warning Banner */}
        {isInterrupted && onRelaunch && !isStreaming && (
          <div className="mt-3 p-3 rounded-xl bg-amber-500/10 border border-amber-500/20 text-amber-600 dark:text-amber-400 text-xs flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>This response was interrupted before completing.</span>
            </div>
            <Button
              size="sm"
              variant="outline"
              onClick={onRelaunch}
              className="h-7 px-2.5 text-xs gap-1.5 bg-background border-amber-500/30 hover:bg-amber-500/10 hover:text-amber-600 dark:hover:text-amber-400"
            >
              <RotateCcw className="h-3 w-3" />
              Re-launch query
            </Button>
          </div>
        )}

        {!isUser && sources.length > 0 && !isStreaming && (
          <SourcesBlock sources={sources} onOpenCitation={(source, i) => setCitation({ source, index: i + 1 })} />
        )}

        {isStreaming && (
          <div className="flex items-center gap-1 mt-3">
            <span className="w-1.5 h-1.5 bg-primary/40 rounded-full" style={{ animation: "pulse-dot 1.4s ease-in-out infinite" }} />
            <span className="w-1.5 h-1.5 bg-primary/40 rounded-full" style={{ animation: "pulse-dot 1.4s ease-in-out 0.2s infinite" }} />
            <span className="w-1.5 h-1.5 bg-primary/40 rounded-full" style={{ animation: "pulse-dot 1.4s ease-in-out 0.4s infinite" }} />
          </div>
        )}

        {!isUser && (
          <CitationViewer citation={citation} onClose={() => setCitation(null)} />
        )}
      </div>
    </div>
  );
}

