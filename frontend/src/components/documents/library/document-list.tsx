"use client";

import { MoreVertical, Trash2, Eye, RefreshCw, PenLine, Check } from "lucide-react";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { FileTypeIcon } from "@/components/documents/file-icon";
import { StatusBadge } from "@/components/documents/status-badge";
import { formatDate } from "./grouping";
import { cn } from "@/lib/utils";
import type { DocumentListItem } from "@/types/api";

interface DocumentRowProps {
  doc: DocumentListItem;
  selected: boolean;
  selectionActive: boolean;
  onToggleSelect: (id: string) => void;
  onOpen: (doc: DocumentListItem) => void;
  onDelete: (id: string) => void;
  onAction: (label: string) => void;
}

export function DocumentRow({
  doc,
  selected,
  selectionActive,
  onToggleSelect,
  onOpen,
  onDelete,
  onAction,
}: DocumentRowProps) {
  const handleRowClick = () => {
    if (selectionActive) onToggleSelect(doc.id);
    else onOpen(doc);
  };

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={handleRowClick}
      onKeyDown={(e) => e.key === "Enter" && handleRowClick()}
      className={cn(
        "group flex cursor-pointer items-center gap-3 rounded-xl border bg-card px-3 py-2.5 outline-none transition-colors",
        "hover:bg-accent/40 focus-visible:ring-2 focus-visible:ring-ring/50",
        selected ? "border-primary" : "border-border"
      )}
    >
      {/* Selection checkbox */}
      <button
        onClick={(e) => {
          e.stopPropagation();
          onToggleSelect(doc.id);
        }}
        title="Select document"
        className={cn(
          "flex h-5 w-5 shrink-0 items-center justify-center rounded border transition-opacity",
          selected
            ? "border-primary opacity-100"
            : "border-border opacity-0 group-hover:opacity-100"
        )}
      >
        {selected && <Check className="h-3.5 w-3.5 text-primary" />}
      </button>

      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border bg-[var(--tint)]">
        <FileTypeIcon type={doc.file_type} className="h-4 w-4 text-muted-foreground" />
      </div>

      <span className="min-w-0 flex-1 truncate text-sm font-medium">{doc.title}</span>

      <StatusBadge status={doc.status} />

      <span className="hidden w-20 shrink-0 text-right font-mono text-[11px] text-muted-foreground sm:block">
        {doc.chunk_count} chunk{doc.chunk_count === 1 ? "" : "s"}
      </span>

      <span className="hidden w-28 shrink-0 text-right text-xs text-muted-foreground md:block">
        {formatDate(doc.created_at)}
      </span>

      <DropdownMenu>
        <DropdownMenuTrigger asChild onClick={(e) => e.stopPropagation()}>
          <button
            className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-muted-foreground opacity-0 transition-opacity hover:bg-accent hover:text-foreground group-hover:opacity-100"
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
  );
}
