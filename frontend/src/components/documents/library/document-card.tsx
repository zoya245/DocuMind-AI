"use client";

import { MoreVertical, Trash2, Eye, RefreshCw, PenLine, Check } from "lucide-react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { FileTypeIcon, FILE_TYPE_LABELS } from "@/components/documents/file-icon";
import { StatusBadge } from "@/components/documents/status-badge";
import { DocumentThumb } from "@/components/documents/document-thumb";
import { formatDate } from "./grouping";
import { cn } from "@/lib/utils";
import type { DocumentListItem } from "@/types/api";

interface DocumentCardProps {
  doc: DocumentListItem;
  selected: boolean;
  selectionActive: boolean;
  onToggleSelect: (id: string) => void;
  onOpen: (doc: DocumentListItem) => void;
  onDelete: (id: string) => void;
  onAction: (label: string) => void;
}

export function DocumentCard({
  doc,
  selected,
  selectionActive,
  onToggleSelect,
  onOpen,
  onDelete,
  onAction,
}: DocumentCardProps) {
  const typeLabel = FILE_TYPE_LABELS[doc.file_type] ?? doc.file_type.toUpperCase();

  const handleCardClick = () => {
    if (selectionActive) onToggleSelect(doc.id);
    else onOpen(doc);
  };

  return (
    <article
      role="button"
      tabIndex={0}
      onClick={handleCardClick}
      onKeyDown={(e) => e.key === "Enter" && handleCardClick()}
      className={cn(
        "group relative flex flex-col overflow-hidden rounded-xl border bg-card text-left cursor-pointer transition-all duration-200 outline-none",
        "hover:-translate-y-0.5 hover:shadow-[0_6px_16px_rgba(0,0,0,0.06)] dark:hover:shadow-[0_6px_16px_rgba(0,0,0,0.35)] focus-visible:ring-2 focus-visible:ring-ring/50",
        selected ? "border-primary" : "border-border"
      )}
    >
      {/* Thumbnail / preview placeholder */}
      <div className="relative aspect-[4/3] overflow-hidden border-b border-border bg-[var(--tint)]">
        <DocumentThumb
          documentId={doc.id}
          fileType={doc.file_type}
          hasThumbnail={doc.has_thumbnail}
          previewText={doc.preview_text}
        />
        <span className="absolute bottom-2 left-2 z-10 rounded bg-card/90 px-1.5 py-0.5 font-mono text-[10px] font-semibold tracking-wide text-muted-foreground border border-border">
          {typeLabel}
        </span>

        {/* Selection checkbox */}
        <button
          onClick={(e) => {
            e.stopPropagation();
            onToggleSelect(doc.id);
          }}
          title="Select document"
          className={cn(
            "absolute left-2 top-2 z-10 flex h-5 w-5 items-center justify-center rounded border bg-card transition-opacity",
            selected
              ? "border-primary opacity-100"
              : "border-border opacity-0 group-hover:opacity-100"
          )}
        >
          {selected && <Check className="h-3.5 w-3.5 text-primary" />}
        </button>
      </div>

      {/* Overflow menu — top-right on hover */}
      <div className="absolute right-1.5 top-1.5 z-10 opacity-0 transition-opacity group-hover:opacity-100">
        <DropdownMenu>
          <DropdownMenuTrigger asChild onClick={(e) => e.stopPropagation()}>
            <button
              className="flex h-7 w-7 items-center justify-center rounded-lg border border-border bg-card text-muted-foreground hover:text-foreground hover:bg-accent"
              title="More actions"
            >
              <MoreVertical className="h-3.5 w-3.5" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-44" onClick={(e) => e.stopPropagation()}>
            <DropdownMenuItem onSelect={() => onOpen(doc)}>
              <Eye className="h-4 w-4 mr-2" />
              View details
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => onAction("Re-process")}>
              <RefreshCw className="h-4 w-4 mr-2" />
              Re-process
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => onAction("Rename")}>
              <PenLine className="h-4 w-4 mr-2" />
              Rename
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              className="text-destructive cursor-pointer"
              onSelect={() => onDelete(doc.id)}
            >
              <Trash2 className="h-4 w-4 mr-2" />
              Delete
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      {/* Meta */}
      <div className="space-y-1.5 p-3">
        <div className="flex items-center gap-2">
          <FileTypeIcon type={doc.file_type} className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
          <span className="truncate text-sm font-medium">{doc.title}</span>
        </div>
        <div className="flex items-center justify-between">
          <StatusBadge status={doc.status} />
          <span className="font-mono text-[11px] text-muted-foreground">
            {doc.chunk_count} chunk{doc.chunk_count === 1 ? "" : "s"}
          </span>
        </div>
        <p className="text-[11px] text-muted-foreground/80">
          Uploaded {formatDate(doc.created_at)}
        </p>
      </div>
    </article>
  );
}
