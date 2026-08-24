import { NavRail } from "@/components/navigation/nav-rail";

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <NavRail />
      <div className="flex flex-1 min-w-0 h-full">{children}</div>
    </div>
  );
}
