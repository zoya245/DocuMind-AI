"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { FileText, MessageSquare, LibraryBig, Sun, Moon } from "lucide-react";
import { useTheme } from "next-themes";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { href: "/chat", label: "Chat", icon: MessageSquare },
  { href: "/library", label: "Library", icon: LibraryBig },
];

export function NavRail() {
  const pathname = usePathname();
  const { theme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);

  useEffect(() => setMounted(true), []);

  const toggleTheme = () => setTheme(theme === "dark" ? "light" : "dark");
  const ThemeIcon = !mounted ? Moon : theme === "dark" ? Sun : Moon;

  return (
    <nav className="relative flex h-full w-16 shrink-0 flex-col items-center border-r border-border bg-sidebar py-4">
      <Link
        href="/chat"
        title="RAG Assistant"
        aria-label="RAG Assistant"
        className="accent-grad-bg motion-pop mb-8 flex h-9 w-9 items-center justify-center rounded-xl text-white shadow-[0_4px_14px_-4px_rgba(168,85,247,0.55)]"
      >
        <FileText className="h-5 w-5" />
      </Link>

      <div className="flex flex-col gap-2">
        {NAV_ITEMS.map((item) => {
          const active =
            pathname === item.href || pathname.startsWith(item.href + "/");
          return (
            <Link
              key={item.href}
              href={item.href}
              title={item.label}
              className={cn(
                "motion-pop relative flex w-14 flex-col items-center gap-1 rounded-xl py-2.5 text-[11px]",
                active
                  ? "accent-bar bg-primary/10 font-medium text-primary"
                  : "text-muted-foreground hover:bg-accent/60 hover:text-foreground"
              )}
            >
              <item.icon className="h-5 w-5" />
              {item.label}
            </Link>
          );
        })}
      </div>

      <div className="mt-auto">
        <button
          onClick={toggleTheme}
          title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          className="motion-pop flex h-9 w-9 items-center justify-center rounded-full border border-border text-muted-foreground hover:bg-accent/60 hover:text-foreground"
        >
          <ThemeIcon className="h-4 w-4" />
        </button>
      </div>
    </nav>
  );
}
