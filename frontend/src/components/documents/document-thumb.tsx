"use client";

import { useEffect, useRef, useState } from "react";
import { FileTypeIcon } from "@/components/documents/file-icon";
import { getAccessToken } from "@/lib/auth";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

const TEXT_PREVIEW_TYPES = new Set(["txt", "md"]);

/**
 * Observe ``ref`` and report the first time it approaches the viewport.
 * One-shot: once visible, thumbnails stay mounted (browser cache handles
 * revisits).
 */
function useInView<T extends HTMLElement>(rootMargin = "200px") {
  const ref = useRef<T | null>(null);
  const [inView, setInView] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el || inView) return;
    if (typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setInView(true);
          observer.disconnect();
        }
      },
      { rootMargin }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [inView, rootMargin]);

  return { ref, inView };
}

interface DocumentThumbProps {
  documentId: string;
  fileType: string;
  /** Capability flag — the PNG itself is fetched from /documents/:id/thumbnail/ */
  hasThumbnail: boolean;
  previewText: string | null;
}

/**
 * Fetch the card thumbnail through the owner-authenticated
 * /documents/:id/thumbnail/ endpoint and expose it as an object URL.
 *
 * <img> tags cannot send Authorization headers, so the blob is fetched with
 * fetch() once the card scrolls into view (thumbnails are small pre-shrunk
 * PNGs). The object URL is revoked on unmount.
 */
function useThumbnailBlob(documentId: string | null, enabled: boolean) {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!enabled || !documentId || failed) return;

    let cancelled = false;
    let created: string | null = null;

    getAccessToken()
      .then((token) =>
        fetch(`${API_BASE}/documents/${documentId}/thumbnail/`, {
          headers: token ? { Authorization: `Bearer ${token}` } : undefined,
        })
      )
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.blob();
      })
      .then((blob) => {
        created = URL.createObjectURL(blob);
        if (!cancelled) setObjectUrl(created);
        else URL.revokeObjectURL(created);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });

    return () => {
      cancelled = true;
      if (created) URL.revokeObjectURL(created);
    };
  }, [documentId, enabled, failed]);

  return objectUrl;
}

/**
 * Thumbnail-area content for library cards:
 * - PDFs with a stored raster — lazy-loaded <img>, cover-fit, top-aligned,
 *   rendered over the placeholder so it doubles as the loading state.
 * - TXT/MD with stored head-of-file — faded live text snippet clipped by
 *   the card, with a fade-to-background gradient at the bottom edge.
 * - Anything else (or generation pending/failed) — tinted placeholder with
 *   a centered file-type icon. Never shows a broken image.
 */
export function DocumentThumb({ documentId, fileType, hasThumbnail, previewText }: DocumentThumbProps) {
  const { ref, inView } = useInView<HTMLDivElement>();
  const wantsImage = fileType === "pdf" && hasThumbnail;
  // Only hit the endpoint when a raster should exist for this document.
  const objectUrl = useThumbnailBlob(
    wantsImage ? documentId : null,
    inView && wantsImage
  );

  const mountImage = objectUrl !== null;
  const showSnippet =
    !mountImage &&
    TEXT_PREVIEW_TYPES.has(fileType) &&
    !!previewText &&
    previewText.trim().length > 0;

  return (
    <div ref={ref} className="absolute inset-0">
      {/* Placeholder / loading layer */}
      {!showSnippet && (
        <>
          <div className="doc-thumb-pattern absolute inset-0" />
          <div className="absolute inset-0 flex items-center justify-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl border border-border bg-card shadow-sm">
              <FileTypeIcon type={fileType} className="h-5 w-5 text-muted-foreground" />
            </div>
          </div>
        </>
      )}

      {showSnippet && (
        <>
          {/* Overflow-hidden parent clips the head of the file to the card */}
          <div className="pointer-events-none absolute inset-0 overflow-hidden p-3 select-none">
            <p className="whitespace-pre-wrap break-words text-[10px] leading-[1.45] text-muted-foreground/85">
              {previewText}
            </p>
          </div>
          {/* Fade the snippet into the thumbnail background at the bottom */}
          <div className="pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-[var(--tint)] to-transparent" />
        </>
      )}

      {mountImage && (
        // eslint-disable-next-line @next/next/no-img-element -- sources are pre-shrunk (<=400px) server-side rasters; next/image adds remote-host config + optimization cost for no benefit
        <img
          src={objectUrl}
          alt=""
          loading="lazy"
          decoding="async"
          draggable={false}
          className="absolute inset-0 h-full w-full object-cover object-top select-none"
        />
      )}
    </div>
  );
}
