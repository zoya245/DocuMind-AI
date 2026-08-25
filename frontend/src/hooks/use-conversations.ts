"use client";

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiFetchAll } from "@/lib/api";
import type { Conversation, Message } from "@/types/api";

const QK = {
  conversations: ["conversations"] as const,
  messages: (id: string) => ["messages", id] as const,
};

export function useConversations() {
  return useQuery({
    queryKey: QK.conversations,
    queryFn: () => apiFetchAll<Conversation>("/conversations/"),
  });
}

export function useCreateConversation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (title?: string) =>
      apiFetch<Conversation>("POST", "/conversations/", {
        body: { title: title || "New Chat" },
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: QK.conversations }),
  });
}

export function useDeleteConversation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiFetch("DELETE", `/conversations/${id}/`),
    onSuccess: () => qc.invalidateQueries({ queryKey: QK.conversations }),
  });
}

export function useMessages(conversationId: string | null) {
  return useQuery({
    queryKey: QK.messages(conversationId ?? ""),
    // The backend returns the full, unpaginated history for this endpoint.
    queryFn: () =>
      apiFetch<Message[]>("GET", `/conversations/${conversationId}/messages/`),
    enabled: conversationId !== null,
  });
}
