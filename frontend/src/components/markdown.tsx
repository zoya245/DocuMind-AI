"use client";

/**
 * Heavy markdown rendering, isolated so it can be lazy-loaded.
 *
 * react-markdown + remark-gfm + rehype-highlight pull in highlight.js's
 * common language set (~36 grammars) — several hundred KB that no route
 * needs until an assistant answer actually renders. This module is loaded
 * via next/dynamic from message bubbles and the document viewer, keeping
 * those routes' initial bundles small.
 */

import Link from "next/link";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
import type { Source } from "@/types/api";

/** Rewrite "[Source N]" markers into internal anchors so react-markdown
 * keeps surrounding formatting intact; partially-streamed markers ("[Source")
 * simply stay literal until their closing bracket arrives. */
export function linkifyCitations(content: string): string {
  return content.replace(/\[Source (\d+)\]/g, "[Source $1](#cite-$1)");
}

interface MarkdownContentProps {
  content: string;
  /** When provided (chat context), [Source N] anchors become clickable chips. */
  sources?: Source[];
  onCiteClick?: (n: number) => void;
}

export default function MarkdownContent({
  content,
  sources,
  onCiteClick,
}: MarkdownContentProps) {
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      rehypePlugins={[rehypeHighlight]}
      components={{
        a: ({ href, children }) => {
          const match = /^#cite-(\d+)$/.exec(href ?? "");
          if (match && onCiteClick) {
            const n = Number(match[1]);
            return (
              <button
                onClick={() => onCiteClick(n)}
                title={sources?.[n - 1]?.document ?? `Source ${n}`}
                className="inline-flex items-center gap-0.5 mx-0.5 -translate-y-0.5 rounded-md border border-source-pill-border bg-source-pill-bg px-1.5 py-px align-middle text-[11px] font-semibold text-source-pill-text transition-colors hover:bg-primary/20 cursor-pointer"
              >
                {n}
              </button>
            );
          }
          if (href?.startsWith("/")) {
            return <Link href={href}>{children}</Link>;
          }
          return (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {children}
            </a>
          );
        },
      }}
    >
      {content}
    </ReactMarkdown>
  );
}
