import type { DocumentListItem } from "@/types/api";

export type StatusFilter = "all" | "ready" | "processing" | "error";

export interface DateGroup {
  key: string;
  label: string;
  docs: DocumentListItem[];
}

const DAY_MS = 86_400_000;

/**
 * Bucket documents into Notion-style date sections. Order is fixed:
 * Previous 7 days → Previous 30 days → Older. Empty buckets are dropped.
 */
export function groupByDate(docs: DocumentListItem[]): DateGroup[] {
  const now = Date.now();
  const buckets: Record<string, DocumentListItem[]> = {
    recent: [],
    month: [],
    older: [],
  };

  for (const doc of docs) {
    const age = now - new Date(doc.created_at).getTime();
    if (age <= 7 * DAY_MS) buckets.recent.push(doc);
    else if (age <= 30 * DAY_MS) buckets.month.push(doc);
    else buckets.older.push(doc);
  }

  return [
    { key: "recent", label: "Previous 7 days", docs: buckets.recent },
    { key: "month", label: "Previous 30 days", docs: buckets.month },
    { key: "older", label: "Older", docs: buckets.older },
  ].filter((g) => g.docs.length > 0);
}

export function matchesStatusFilter(
  doc: DocumentListItem,
  filter: StatusFilter
): boolean {
  if (filter === "all") return true;
  if (filter === "processing") return doc.status === "pending" || doc.status === "processing";
  return doc.status === filter;
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function formatCount(n: number): string {
  return String(n).padStart(2, "0");
}
