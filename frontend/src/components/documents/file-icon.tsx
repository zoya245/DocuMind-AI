import { FileText, FileCode, FileIcon } from "lucide-react";

export function FileTypeIcon({ type, className }: { type: string; className?: string }) {
  switch (type) {
    case "pdf":
      return <FileText className={className} />;
    case "md":
      return <FileCode className={className} />;
    default:
      return <FileIcon className={className} />;
  }
}

export const FILE_TYPE_LABELS: Record<string, string> = {
  pdf: "PDF",
  md: "MD",
  txt: "TXT",
};
