"use client";

import { use, useState, useEffect, useCallback } from "react";
import { useAuth } from "@/components/auth/auth-provider";
import { useRouter } from "next/navigation";
import { getAccessToken } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { ArrowLeft, Download, Loader2 } from "lucide-react";
import dynamic from "next/dynamic";

// Markdown (react-markdown + remark-gfm) is only needed for txt/md previews
// after the file text arrives — keep it out of the route's initial bundle.
const MarkdownContent = dynamic(() => import("@/components/markdown"), {
  ssr: false,
});

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

export default function DocumentViewPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const { isAuthenticated, isLoading: authLoading } = useAuth();
  const router = useRouter();

  const [doc, setDoc] = useState<{
    id: string;
    title: string;
    file_type: string;
    status: string;
  } | null>(null);
  // Object URL of the fetched original — powers both the PDF iframe and the
  // download button (plain <a href> cannot send Authorization headers).
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [content, setContent] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!authLoading && !isAuthenticated) {
      router.replace("/login");
    }
  }, [isAuthenticated, authLoading, router]);

  useEffect(() => {
    if (!isAuthenticated || !id) return;

    let revoked = false;
    let createdUrl: string | null = null;

    (async () => {
      const token = await getAccessToken();
      if (!token) return;

      const authHeaders = { Authorization: `Bearer ${token}` };

      try {
        // Metadata and original file are independent — fetch in parallel.
        // (Previously the file fetch waited on the metadata round-trip,
        // adding a full API latency to first paint.)
        const [metaRes, fileRes] = await Promise.all([
          fetch(`${API_BASE}/documents/${id}/`, { headers: authHeaders }),
          fetch(`${API_BASE}/documents/${id}/file/`, { headers: authHeaders }),
        ]);

        if (metaRes.status === 404) throw new Error("Document not found");
        if (!metaRes.ok) throw new Error(`Request failed (${metaRes.status})`);
        if (!fileRes.ok) throw new Error("Failed to fetch document file");
        if (revoked) return;

        const data = await metaRes.json();
        if (revoked) return;
        setDoc(data);

        if (data.file_type === "pdf") {
          const blob = await fileRes.blob();
          createdUrl = URL.createObjectURL(blob);
          if (!revoked) setBlobUrl(createdUrl);
        } else {
          const text = await fileRes.text();
          if (revoked) return;
          setContent(text);
        }
        setLoading(false);
      } catch (err) {
        const message =
          err instanceof Error ? err.message : "Failed to load document";
        if (!revoked) {
          setError(message);
          setLoading(false);
        }
      }
    })();

    return () => {
      revoked = true;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [id, isAuthenticated]);

  // Text formats: build the download blob only when requested, then release it.
  const handleDownloadText = useCallback(() => {
    if (content === null || !doc) return;
    const url = URL.createObjectURL(new Blob([content], { type: "text/plain" }));
    const a = window.document.createElement("a");
    a.href = url;
    a.download = doc.title;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }, [content, doc]);

  if (authLoading || !isAuthenticated) {
    return (
      <div className="flex items-center justify-center h-screen">
        <div className="h-6 w-6 border-2 border-current border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }

  return (
    <div className="flex flex-col h-screen bg-background">
      <div className="flex items-center gap-3 px-4 py-3 border-b border-border shrink-0">
        <Button
          variant="ghost"
          size="icon"
          className="h-8 w-8"
          onClick={() => router.back()}
          aria-label="Go back"
        >
          <ArrowLeft className="h-4 w-4" />
        </Button>
        <div className="flex-1 min-w-0">
          <h1 className="text-sm font-semibold truncate">
            {loading ? "Loading..." : doc?.title || "Document"}
          </h1>
          {doc && (
            <p className="text-[11px] text-muted-foreground uppercase">
              {doc.file_type}
            </p>
          )}
        </div>
        {doc?.status === "ready" && doc.file_type === "pdf" && blobUrl && (
          <Button variant="ghost" size="sm" asChild>
            {/* Same-origin blob — carries the session implicitly */}
            <a href={blobUrl} download={doc.title}>
              <Download className="h-4 w-4 mr-1.5" />
              Download
            </a>
          </Button>
        )}
        {doc?.status === "ready" && doc.file_type !== "pdf" && content !== null && (
          <Button variant="ghost" size="sm" onClick={handleDownloadText}>
            <Download className="h-4 w-4 mr-1.5" />
            Download
          </Button>
        )}
      </div>

      <div className="flex-1 min-h-0">
        {loading && (
          <div className="flex items-center justify-center h-full">
            <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
          </div>
        )}

        {error && (
          <div className="flex flex-col items-center justify-center h-full gap-2 text-muted-foreground text-sm">
            <span>{error}</span>
            <Button variant="outline" size="sm" onClick={() => router.push("/library")}>
              Back to library
            </Button>
          </div>
        )}

        {!loading && !error && doc?.file_type === "pdf" && blobUrl && (
          <iframe src={blobUrl} className="w-full h-full border-0" title={doc.title} />
        )}

        {!loading && !error && doc?.file_type === "md" && content && (
          <div className="max-w-4xl mx-auto px-8 py-8 overflow-auto h-full prose prose-sm dark:prose-invert">
            <MarkdownContent content={content} />
          </div>
        )}

        {!loading && !error && doc?.file_type === "txt" && content && (
          <div className="max-w-4xl mx-auto px-8 py-8 overflow-auto h-full">
            <pre className="text-sm whitespace-pre-wrap font-mono leading-relaxed">
              {content}
            </pre>
          </div>
        )}
      </div>
    </div>
  );
}
