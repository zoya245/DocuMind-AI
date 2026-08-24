"use client";

import { useCallback, useRef, useState } from "react";
import { FileUp } from "lucide-react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";

const MAX_FILE_SIZE_MB = 20;
const ALLOWED_TYPES = ["pdf", "txt", "md"];

/**
 * Validate + upload a batch of files. Shared by every upload entry point
 * (page dropzone, header button, empty-state zone).
 */
export async function processFiles(
  files: FileList | File[],
  upload: (file: File) => Promise<unknown>
) {
  for (const file of Array.from(files)) {
    if (file.size > MAX_FILE_SIZE_MB * 1024 * 1024) {
      toast.error(`${file.name} exceeds ${MAX_FILE_SIZE_MB} MB limit`);
      continue;
    }
    const ext = file.name.split(".").pop()?.toLowerCase();
    if (!ext || !ALLOWED_TYPES.includes(ext)) {
      toast.error(`${file.name}: unsupported file type`);
      continue;
    }
    try {
      await upload(file);
      toast.success(`${file.name} uploaded`);
    } catch {
      toast.error(`Failed to upload ${file.name}`);
    }
  }
}

interface UploadDropzoneProps {
  onFiles: (files: FileList) => void;
  isPending?: boolean;
  compact?: boolean;
  className?: string;
}

export function UploadDropzone({ onFiles, isPending, compact, className }: UploadDropzoneProps) {
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setDragging(false);
      if (e.dataTransfer.files.length) onFiles(e.dataTransfer.files);
    },
    [onFiles]
  );

  return (
    <div
      role="button"
      tabIndex={0}
      className={cn(
        "relative border-2 border-dashed rounded-xl text-center transition-all duration-200 cursor-pointer",
        compact ? "p-4" : "p-10",
        dragging
          ? "border-primary bg-primary/5 scale-[1.01]"
          : "border-border hover:border-primary/30 hover:bg-accent/20",
        className
      )}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
      onClick={() => inputRef.current?.click()}
      onKeyDown={(e) => e.key === "Enter" && inputRef.current?.click()}
    >
      <input
        ref={inputRef}
        type="file"
        className="hidden"
        accept=".pdf,.txt,.md"
        multiple
        onChange={(e) => e.target.files && onFiles(e.target.files)}
      />
      <FileUp
        className={cn(
          "mx-auto mb-2 transition-colors",
          compact ? "h-5 w-5" : "h-7 w-7",
          dragging ? "text-primary" : "text-muted-foreground/50"
        )}
      />
      <p className={cn("font-medium text-muted-foreground", compact ? "text-xs" : "text-sm")}>
        {isPending ? "Uploading..." : compact ? "Drop files here to upload" : "Drop files or click to upload"}
      </p>
      {!compact && (
        <p className="text-[11px] text-muted-foreground/60 mt-1">
          PDF, TXT, MD — up to {MAX_FILE_SIZE_MB} MB
        </p>
      )}
    </div>
  );
}
