"use client";

import { useRef, useEffect, useCallback } from "react";
import Link from "next/link";
import { FileText, BookOpen } from "lucide-react";
import { useMessages } from "@/hooks/use-conversations";
import { useDocuments } from "@/hooks/use-documents";
import { useQueryStream } from "@/hooks/use-query-stream";
import { MessageBubble } from "./message-bubble";
import { ChatInput } from "./chat-input";
import type { Message, Source } from "@/types/api";

/** Deep-link to /library showing how many documents are queryable. */
function DocumentsReadyLink() {
  const { data } = useDocuments();
  if (!data) return null;
  const ready = data.filter((d) => d.status === "ready").length;

  return (
    <div className="flex justify-center pb-1">
      <Link
        href="/library"
        className="motion-pop inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3.5 py-1 text-xs text-muted-foreground hover:text-foreground hover:border-grad-purple/40"
      >
        <FileText className="h-3.5 w-3.5" />
        {ready > 0
          ? `${ready} document${ready === 1 ? "" : "s"} ready · Open Library`
          : "Open document library"}
      </Link>
    </div>
  );
}

/** Sentinel id for the in-flight assistant message (not yet persisted). */
const STREAMING_MESSAGE_ID = "__streaming__";

export function ChatView({ conversationId }: { conversationId: string }) {
  const { data: messages, isLoading } = useMessages(conversationId);
  const { streaming, query, stop } = useQueryStream(conversationId);
  const bottomRef = useRef<HTMLDivElement>(null);

  const allMessages: (Message | { role: "assistant"; content: string; sources: Source[]; id: string; created_at: string })[] = [
    ...(messages || []),
  ];

  if (streaming) {
    allMessages.push({
      role: "assistant",
      content: streaming.content,
      sources: streaming.sources,
      id: STREAMING_MESSAGE_ID,
      created_at: new Date().toISOString(),
    });
  }

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [allMessages.length, streaming?.content]);

  const handleSend = useCallback(
    (question: string) => {
      query(question);
    },
    [query]
  );

  const handleRelaunch = useCallback(
    (index: number) => {
      if (!messages || messages.length === 0) return;
      const targetMsg = messages[index];
      if (!targetMsg) return;

      let questionToRelaunch = "";
      if (targetMsg.role === "user") {
        questionToRelaunch = targetMsg.content;
      } else {
        // Find preceding user message
        for (let i = index - 1; i >= 0; i--) {
          if (messages[i].role === "user") {
            questionToRelaunch = messages[i].content;
            break;
          }
        }
      }

      if (questionToRelaunch) {
        query(questionToRelaunch);
      }
    },
    [messages, query]
  );

  if (isLoading) {
    return (
      <div className="flex-1 flex items-center justify-center">
        <div className="flex flex-col items-center gap-3 text-muted-foreground">
          <div className="h-8 w-8 border-2 border-primary/30 border-t-primary rounded-full animate-spin" />
          <p className="text-sm">Loading messages...</p>
        </div>
      </div>
    );
  }

  if (allMessages.length === 0) {
    return (
      <div className="flex flex-col flex-1 min-h-0">
        {/* Empty conversation: orb, copy, and input float together, centered */}
        <div className="flex-1 flex items-center justify-center min-h-0">
          <div className="w-full max-w-3xl animate-fade-in">
            <div className="flex flex-col items-center text-center px-4">
              <div className="orb orb-pulse mb-5">
                <BookOpen className="h-7 w-7" />
              </div>
              <h2 className="text-lg font-medium tracking-tight mb-1">
                Ask your documents
              </h2>
              <p className="text-sm text-muted-foreground max-w-xs leading-relaxed">
                Upload research papers, reports, or notes — then ask questions to get cited, sourced answers.
              </p>
            </div>
            <div className="mt-2">
              <DocumentsReadyLink />
            </div>
            <ChatInput
              onSend={handleSend}
              onStop={stop}
              isStreaming={streaming?.isStreaming || false}
            />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col flex-1 min-h-0">
      <div className="flex-1 overflow-y-auto">
        <div className="max-w-3xl mx-auto px-6 py-8 space-y-2">
          {allMessages.map((msg, index) => (
            <MessageBubble
              key={msg.id}
              role={msg.role}
              content={msg.content}
              sources={msg.sources}
              isStreaming={streaming !== null && "isStreaming" in streaming && streaming.isStreaming && msg.id === STREAMING_MESSAGE_ID}
              onRelaunch={msg.id !== STREAMING_MESSAGE_ID ? () => handleRelaunch(index) : undefined}
            />
          ))}
          <div ref={bottomRef} />
        </div>
      </div>
      <DocumentsReadyLink />
      <ChatInput
        onSend={handleSend}
        onStop={stop}
        isStreaming={streaming?.isStreaming || false}
      />
    </div>
  );
}
