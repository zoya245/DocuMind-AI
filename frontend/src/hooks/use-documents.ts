"use client";

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiFetchAll, apiUpload } from "@/lib/api";
import type { Document, DocumentListItem } from "@/types/api";

const QK = {
  documents: ["documents"] as const,
  document: (id: string) => ["documents", id] as const,
};

export function useDocuments() {
  return useQuery({
    queryKey: QK.documents,
    queryFn: () => apiFetchAll<DocumentListItem>("/documents/"),
    refetchInterval: (query) => {
      const docs = query.state.data ?? [];
      return docs.some((d) => d.status === "pending" || d.status === "processing")
        ? 3000
        : false;
    },
  });
}

export function useDocument(id: string | null) {
  return useQuery({
    queryKey: QK.document(id ?? ""),
    queryFn: () => apiFetch<Document>("GET", `/documents/${id}/`),
    enabled: id !== null,
  });
}

export function useUploadDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => apiUpload("/documents/", file),
    onSuccess: () => qc.invalidateQueries({ queryKey: QK.documents }),
  });
}

export function useDeleteDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiFetch("DELETE", `/documents/${id}/`),
    onSuccess: () => qc.invalidateQueries({ queryKey: QK.documents }),
  });
}
