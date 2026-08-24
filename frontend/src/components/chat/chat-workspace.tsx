"use client";

import { AppShell } from "@/components/layout/app-shell";
import { Sidebar } from "@/components/sidebar/conversation-list";
import { ChatView } from "@/components/chat/chat-view";
import { useRequireAuth } from "@/hooks/use-require-auth";
import { MessageSquareText } from "lucide-react";

function NoConversationState() {
  return (
    <div className="flex-1 flex items-center justify-center">
      <div className="flex flex-col items-center text-center animate-fade-in">
        <div className="flex items-center justify-center w-16 h-16 rounded-2xl bg-muted mb-6">
          <MessageSquareText className="h-8 w-8 text-muted-foreground" />
        </div>
        <h2 className="text-lg font-medium mb-1">No conversation selected</h2>
        <p className="text-sm text-muted-foreground max-w-sm">
          Select a conversation from the sidebar or start a new one to begin chatting with your documents.
        </p>
      </div>
    </div>
  );
}

export function ChatWorkspace({ conversationId }: { conversationId?: number }) {
  const { isAuthenticated, isLoading } = useRequireAuth();

  if (isLoading) {
    return (
      <div className="flex items-center justify-center h-screen">
        <div className="h-6 w-6 border-2 border-current border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }

  if (!isAuthenticated) return null;

  return (
    <AppShell>
      {/* Conversations sidebar — stays within the Chat page */}
      <div className="w-72 shrink-0 h-full border-r border-border/80">
        <Sidebar />
      </div>

      {conversationId ? (
        <ChatView conversationId={conversationId} />
      ) : (
        <NoConversationState />
      )}
    </AppShell>
  );
}
