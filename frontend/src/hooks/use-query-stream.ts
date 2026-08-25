"use client";

import { useCallback, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiStream, SessionExpiredError } from "@/lib/api";
import type { Source } from "@/types/api";

interface StreamingMessage {
  role: "assistant";
  content: string;
  sources: Source[];
  isStreaming: boolean;
  isInterrupted?: boolean;
}

export function useQueryStream(conversationId: string) {
  const [streaming, setStreaming] = useState<StreamingMessage | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const queryClient = useQueryClient();
  const router = useRouter();

  const query = useCallback(
    async (question: string) => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }

      const controller = new AbortController();
      abortControllerRef.current = controller;

      setStreaming({
        role: "assistant",
        content: "",
        sources: [],
        isStreaming: true,
      });

      // Immediately invalidate queries so user prompt shows in message list
      queryClient.invalidateQueries({ queryKey: ["messages", conversationId] });

      try {
        await apiStream(
          `/conversations/${conversationId}/query/`,
          question,
          (text) => {
            if (controller.signal.aborted) return;
            setStreaming((prev) =>
              prev
                ? { ...prev, content: prev.content + text }
                : prev
            );
          },
          (sources) => {
            if (controller.signal.aborted) return;
            setStreaming(null);
            queryClient.invalidateQueries({ queryKey: ["messages", conversationId] });
          },
          (error) => {
            if (controller.signal.aborted) return;
            setStreaming(null);
            queryClient.invalidateQueries({ queryKey: ["messages", conversationId] });
            toast.error(`Query failed: ${error}`);
          },
          (title) => {
            if (controller.signal.aborted) return;
            // Conversation just got auto-titled server-side; refresh sidebar
            queryClient.invalidateQueries({ queryKey: ["conversations"] });
          },
          controller.signal
        );
      } catch (err: unknown) {
        setStreaming(null);
        queryClient.invalidateQueries({ queryKey: ["messages", conversationId] });
        if (err instanceof SessionExpiredError) {
          toast.error(err.message);
          router.replace("/login");
        } else if ((err as Error)?.name !== "AbortError") {
          toast.error("Query failed — please try again.");
        }
      } finally {
        if (abortControllerRef.current === controller) {
          abortControllerRef.current = null;
        }
      }
    },
    [conversationId, queryClient, router]
  );

  const stop = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setStreaming(null);
    queryClient.invalidateQueries({ queryKey: ["messages", conversationId] });
  }, [conversationId, queryClient]);

  const reset = useCallback(() => {
    setStreaming(null);
  }, []);

  return { streaming, query, stop, reset };
}

