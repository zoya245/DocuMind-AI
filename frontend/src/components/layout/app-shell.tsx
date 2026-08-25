import { NavRail } from "@/components/navigation/nav-rail";

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen p-3 sm:p-4">
      <div className="app-frame flex h-[calc(100vh-1.5rem)] sm:h-[calc(100vh-2rem)]">
        <NavRail />
        {/* Sits above the frame's nebula pseudo-element */}
        <div className="relative flex flex-1 min-w-0 h-full">{children}</div>
      </div>
    </div>
  );
}
