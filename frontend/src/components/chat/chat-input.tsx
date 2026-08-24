"use client";

import { useState, useRef, useEffect } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { ArrowUp, Square } from "lucide-react";

interface ChatInputProps {
  onSend: (message: string) => void;
  onStop?: () => void;
  isStreaming?: boolean;
  disabled?: boolean;
}

export function ChatInput({ onSend, onStop, isStreaming, disabled }: ChatInputProps) {
  const [value, setValue] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 150)}px`;
    }
  }, [value]);

  const handleSubmit = () => {
    const trimmed = value.trim();
    if (!trimmed || disabled || isStreaming) return;
    onSend(trimmed);
    setValue("");
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  return (
    <div className="border-t border-border bg-background px-6 py-4">
      <div className="max-w-3xl mx-auto">
        <div className="flex gap-2.5 items-end bg-card rounded-xl border border-border p-2 transition-all duration-200 focus-within:border-brand focus-within:shadow-[0_2px_10px_rgba(0,0,0,0.05)] dark:focus-within:shadow-[0_2px_10px_rgba(0,0,0,0.3)]">
          <Textarea
            ref={textareaRef}
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={isStreaming ? "Generating answer..." : "Ask a question about your documents..."}
            disabled={disabled && !isStreaming}
            rows={1}
            className="min-h-[40px] max-h-[150px] resize-none border-0 bg-transparent focus-visible:ring-0 focus-visible:ring-offset-0 px-2 py-1.5 text-[15px] placeholder:text-muted-foreground/60"
          />
          {isStreaming ? (
            <Button
              size="icon"
              onClick={onStop}
              className="h-9 w-9 shrink-0 rounded-lg bg-destructive hover:bg-destructive/90 text-destructive-foreground transition-colors"
              title="Stop generating"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
            </Button>
          ) : (
            <Button
              size="icon"
              onClick={handleSubmit}
              disabled={disabled || !value.trim()}
              className="h-9 w-9 shrink-0 rounded-lg bg-primary-strong hover:bg-primary-strong/90 text-primary-foreground disabled:bg-muted disabled:text-muted-foreground/50 transition-colors"
            >
              <ArrowUp className="h-4 w-4" />
            </Button>
          )}
        </div>
        <p className="text-[11px] text-muted-foreground/50 text-center mt-2">
          Press <kbd className="px-1 py-0.5 rounded border border-border bg-muted/50 text-[10px] font-mono">Enter</kbd> to send, <kbd className="px-1 py-0.5 rounded border border-border bg-muted/50 text-[10px] font-mono">Shift+Enter</kbd> for newline
        </p>
      </div>
    </div>
  );
}

