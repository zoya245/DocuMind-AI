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
    <div className="px-6 pt-2 pb-4">
      <div className="max-w-3xl mx-auto">
        <div className="input-frame flex gap-2.5 items-end p-2">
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
              className="h-9 w-9 shrink-0 rounded-full bg-destructive hover:bg-destructive/90 text-destructive-foreground transition-colors"
              title="Stop generating"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
            </Button>
          ) : (
            <Button
              size="icon"
              onClick={handleSubmit}
              disabled={disabled || !value.trim()}
              className="accent-grad-bg motion-pop h-9 w-9 shrink-0 rounded-full text-white shadow-[0_4px_14px_-4px_rgba(168,85,247,0.55)] disabled:bg-none disabled:bg-muted disabled:text-muted-foreground/50 disabled:shadow-none transition-colors"
              title="Send question"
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

