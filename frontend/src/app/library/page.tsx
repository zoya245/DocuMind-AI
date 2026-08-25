"use client";

import { useRef, useState } from "react";
import {
  Search,
  Upload,
  ArrowDown,
  LayoutGrid,
  List,
  ChevronDown,
  Filter,
  FileText,
  Trash2,
} from "lucide-react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { AppShell } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import {
  useDocuments,
  useUploadDocument,
  useDeleteDocument,
} from "@/hooks/use-documents";
import { useRequireAuth } from "@/hooks/use-require-auth";
import { processFiles, UploadDropzone } from "@/components/documents/upload-dropzone";
import { DocumentCard } from "@/components/documents/library/document-card";
import { DocumentRow } from "@/components/documents/library/document-list";
import { DocumentDetailDrawer } from "@/components/documents/library/document-detail-drawer";
import {
  groupByDate,
  matchesStatusFilter,
  formatCount,
  type StatusFilter,
} from "@/components/documents/library/grouping";
import { cn } from "@/lib/utils";
import { toast } from "sonner";
import type { DocumentListItem } from "@/types/api";

type ViewMode = "grid" | "list";

const STATUS_TABS: { key: StatusFilter; label: string }[] = [
  { key: "all", label: "All documents" },
  { key: "ready", label: "Ready" },
  { key: "processing", label: "Processing" },
  { key: "error", label: "Error" },
];

const GROUP_BY_OPTIONS = ["Date", "Status", "File type"];
const SORT_OPTIONS = ["Name", "Date", "Size"];

export default function LibraryPage() {
  const { isAuthenticated, isLoading: authLoading } = useRequireAuth();
  const { data, isLoading } = useDocuments();
  const upload = useUploadDocument();
  const deleteDoc = useDeleteDocument();

  const uploadInputRef = useRef<HTMLInputElement>(null);

  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [view, setView] = useState<ViewMode>("grid");
  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [detailDoc, setDetailDoc] = useState<DocumentListItem | null>(null);
  const [deleteId, setDeleteId] = useState<string | null>(null);

  if (authLoading) {
    return (
      <div className="flex items-center justify-center h-screen">
        <div className="h-6 w-6 border-2 border-current border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }

  if (!isAuthenticated) return null;

  const docs = data ?? [];

  const filtered = docs
    .filter((d) => matchesStatusFilter(d, statusFilter))
    .filter((d) => !query || d.title.toLowerCase().includes(query.toLowerCase()));

  // Default ordering: newest first within each group.
  const sorted = [...filtered].sort(
    (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
  );
  const groups = groupByDate(sorted);

  const handleFiles = (files: FileList) => processFiles(files, upload.mutateAsync);

  const toggleSelect = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleDelete = async () => {
    if (deleteId === null) return;
    try {
      await deleteDoc.mutateAsync(deleteId);
      toast.success("Document deleted");
      setSelected((prev) => {
        const next = new Set(prev);
        next.delete(deleteId);
        return next;
      });
      setDetailDoc((prev) => (prev?.id === deleteId ? null : prev));
    } catch {
      toast.error("Failed to delete document");
    }
    setDeleteId(null);
  };

  // Extension point: wire bulk deletion once a bulk endpoint (or sequential
  // per-document deletes) is approved — see PART 4 scope note.
  const handleBulkDelete = () => {
    toast.info(`Bulk delete for ${selected.size} documents not wired yet`);
  };

  const stubAction = (label: string) => toast.info(`${label} — not wired yet`);

  const selectionActive = selected.size > 0;
  const isEmptyLibrary = docs.length === 0 && !isLoading;

  return (
    <AppShell>
      <input
        ref={uploadInputRef}
        type="file"
        className="hidden"
        accept=".pdf,.txt,.md"
        multiple
        onChange={(e) => e.target.files && handleFiles(e.target.files)}
      />

      <div className="flex h-full min-w-0 flex-1 flex-col overflow-y-auto">
        {/* ===== Page header ===== */}
        <header className="flex flex-wrap items-center justify-between gap-3 px-8 pt-7">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
              <FileText className="h-5 w-5" />
            </div>
            <h1 className="text-xl font-medium tracking-tight">Documents</h1>
          </div>

          <div className="flex items-center gap-2">
            {searchOpen ? (
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                <input
                  autoFocus
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") {
                      setQuery("");
                      setSearchOpen(false);
                    }
                  }}
                  placeholder="Search documents..."
                  className="h-9 w-56 rounded-lg border border-border bg-card pl-9 pr-3 text-sm outline-none transition-shadow placeholder:text-muted-foreground/60 focus:border-primary focus:shadow-[0_2px_10px_rgba(0,0,0,0.05)] dark:focus:shadow-[0_2px_10px_rgba(0,0,0,0.3)]"
                />
              </div>
            ) : (
              <Button
                variant="ghost"
                size="sm"
                className="gap-1.5 text-muted-foreground hover:text-foreground hover:bg-accent/60"
                onClick={() => setSearchOpen(true)}
              >
                <Search className="h-4 w-4" />
                Search
              </Button>
            )}
            <Button size="sm" className="gap-1.5" onClick={() => uploadInputRef.current?.click()}>
              <Upload className="h-4 w-4" />
              Upload
            </Button>
          </div>
        </header>

        {isEmptyLibrary ? (
          /* ===== Empty state — dropzone as the page's main content ===== */
          <div className="flex flex-1 items-center justify-center px-8 pb-16">
            <div className="w-full max-w-lg animate-fade-in text-center">
              <h2 className="mb-1 text-lg font-medium">Your library is empty</h2>
              <p className="mb-6 text-sm text-muted-foreground">
                Upload research papers, reports, or notes to start asking questions against them.
              </p>
              <UploadDropzone onFiles={handleFiles} isPending={upload.isPending} />
            </div>
          </div>
        ) : (
          <>
            {/* ===== Filter / view toolbar ===== */}
            <div className="sticky top-0 z-20 mt-5 bg-background/95 px-8 py-3">
              <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-border pb-3">
                {/* Status tabs */}
                <div className="flex items-center gap-0.5 rounded-lg border border-border bg-[var(--tint)] p-0.5">
                  {STATUS_TABS.map((tab) => (
                    <button
                      key={tab.key}
                      onClick={() => {
                        setStatusFilter(tab.key);
                        setSelected(new Set());
                      }}
                      className={cn(
                        "rounded-md px-3 py-1.5 text-xs font-medium transition-colors",
                        statusFilter === tab.key
                          ? "bg-primary/10 text-primary"
                          : "text-muted-foreground hover:text-foreground"
                      )}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>

                {/* Utility controls */}
                <div className="flex items-center gap-2">
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button variant="ghost" size="sm" className="gap-1.5 text-muted-foreground hover:text-foreground hover:bg-accent/60">
                        Group by: Date
                        <ChevronDown className="h-3.5 w-3.5" />
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="start">
                      {GROUP_BY_OPTIONS.map((opt) => (
                        <DropdownMenuItem key={opt} onSelect={() => stubAction(`Group by ${opt.toLowerCase()}`)}>
                          {opt}
                        </DropdownMenuItem>
                      ))}
                    </DropdownMenuContent>
                  </DropdownMenu>

                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button variant="ghost" size="sm" className="gap-1.5 text-muted-foreground hover:text-foreground hover:bg-accent/60">
                        Sort: Date
                        <ArrowDown className="h-3.5 w-3.5" />
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="start">
                      {SORT_OPTIONS.map((opt) => (
                        <DropdownMenuItem key={opt} onSelect={() => stubAction(`Sort by ${opt.toLowerCase()}`)}>
                          {opt}
                        </DropdownMenuItem>
                      ))}
                    </DropdownMenuContent>
                  </DropdownMenu>

                  {/* Grid / list toggle */}
                  <div className="flex items-center gap-0.5 rounded-lg border border-border p-0.5">
                    <button
                      onClick={() => setView("grid")}
                      title="Grid view"
                      className={cn(
                        "rounded-md p-1.5 transition-colors",
                        view === "grid"
                          ? "bg-primary/10 text-primary"
                          : "text-muted-foreground hover:text-foreground"
                      )}
                    >
                      <LayoutGrid className="h-3.5 w-3.5" />
                    </button>
                    <button
                      onClick={() => setView("list")}
                      title="List view"
                      className={cn(
                        "rounded-md p-1.5 transition-colors",
                        view === "list"
                          ? "bg-primary/10 text-primary"
                          : "text-muted-foreground hover:text-foreground"
                      )}
                    >
                      <List className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  <Button
                    variant="ghost"
                    size="sm"
                    className="gap-1.5 text-muted-foreground hover:text-foreground hover:bg-accent/60"
                    onClick={() => stubAction("Advanced filters")}
                  >
                    <Filter className="h-3.5 w-3.5" />
                    Filter
                  </Button>
                </div>
              </div>
            </div>

            {/* ===== Body ===== */}
            <div className="flex-1 px-8 pb-24">
              {isLoading ? (
                <div className="grid grid-cols-1 gap-4 pt-5 sm:grid-cols-2 xl:grid-cols-4">
                  {Array.from({ length: 4 }).map((_, i) => (
                    <div key={i} className="aspect-[4/3] animate-pulse rounded-xl border border-border bg-card" />
                  ))}
                  <div className="sr-only">Loading documents…</div>
                </div>
              ) : groups.length === 0 ? (
                /* No match for current filter/search — dashed dropzone card */
                <div className="grid grid-cols-1 gap-4 pt-5 sm:grid-cols-2 xl:grid-cols-4">
                  <UploadDropzone compact onFiles={handleFiles} isPending={upload.isPending} />
                  <div className="col-span-full mt-2 text-sm text-muted-foreground">
                    No documents match this filter. Upload something new or adjust the filters.
                  </div>
                </div>
              ) : view === "grid" ? (
                <>
                  {/* Compact persistent dropzone entry point */}
                  <div className="pt-5">
                    <UploadDropzone compact onFiles={handleFiles} isPending={upload.isPending} />
                  </div>

                  {groups.map((group) => (
                    <section key={group.key} className="pt-7">
                      <div className="mb-3 flex items-center gap-2.5">
                        <h2 className="text-sm font-medium">{group.label}</h2>
                        <span className="rounded-md border border-border bg-card px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                          {formatCount(group.docs.length)}
                        </span>
                      </div>
                      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                        {group.docs.map((doc) => (
                          <DocumentCard
                            key={doc.id}
                            doc={doc}
                            selected={selected.has(doc.id)}
                            selectionActive={selectionActive}
                            onToggleSelect={toggleSelect}
                            onOpen={setDetailDoc}
                            onDelete={setDeleteId}
                            onAction={stubAction}
                          />
                        ))}
                      </div>
                    </section>
                  ))}
                </>
              ) : (
                <div className="space-y-6 pt-6">
                  {groups.map((group) => (
                    <section key={group.key}>
                      <div className="mb-2.5 flex items-center gap-2.5">
                        <h2 className="text-sm font-medium">{group.label}</h2>
                        <span className="rounded-md border border-border bg-card px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                          {formatCount(group.docs.length)}
                        </span>
                      </div>
                      <div className="space-y-2">
                        {group.docs.map((doc) => (
                          <DocumentRow
                            key={doc.id}
                            doc={doc}
                            selected={selected.has(doc.id)}
                            selectionActive={selectionActive}
                            onToggleSelect={toggleSelect}
                            onOpen={setDetailDoc}
                            onDelete={setDeleteId}
                            onAction={stubAction}
                          />
                        ))}
                      </div>
                    </section>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>

      {/* ===== Bulk action bar ===== */}
      {selectionActive && (
        <div className="fixed bottom-6 left-1/2 z-40 flex -translate-x-1/2 items-center gap-3 rounded-full border border-border bg-popover py-2 pl-5 pr-2 shadow-lg">
          <span className="text-sm">
            {selected.size} document{selected.size === 1 ? "" : "s"} selected
          </span>
          <div className="h-5 w-px bg-border" />
          <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>
            Clear
          </Button>
          <Button size="sm" variant="destructive" className="gap-1.5" onClick={handleBulkDelete}>
            <Trash2 className="h-3.5 w-3.5" />
            Delete
          </Button>
        </div>
      )}

      {/* ===== Detail drawer ===== */}
      <DocumentDetailDrawer doc={detailDoc} onClose={() => setDetailDoc(null)} />

      {/* ===== Delete confirmation ===== */}
      <AlertDialog open={deleteId !== null} onOpenChange={() => setDeleteId(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete document?</AlertDialogTitle>
            <AlertDialogDescription>
              This will permanently delete the document and all its chunks.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={handleDelete}
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
            >
              Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </AppShell>
  );
}
