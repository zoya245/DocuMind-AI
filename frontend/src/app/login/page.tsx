"use client";

import { useEffect } from "react";
import { SignIn } from "@clerk/nextjs";
import { useAuth } from "@/components/auth/auth-provider";
import { useRouter } from "next/navigation";

/**
 * Default Clerk sign-in screen — no custom chrome or theming beyond the
 * global ClerkProvider appearance (shadcn theme) set in app/layout.tsx.
 */
export default function LoginPage() {
  const { isAuthenticated, isLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && isAuthenticated) {
      router.replace("/");
    }
  }, [isAuthenticated, isLoading, router]);

  if (isLoading) {
    return (
      <div className="flex h-screen items-center justify-center bg-background">
        <div className="h-6 w-6 border-2 border-primary/30 border-t-primary rounded-full animate-spin" />
      </div>
    );
  }

  if (isAuthenticated) return null;

  return (
    <div className="flex min-h-screen items-center justify-center bg-background">
      <SignIn signUpUrl="/sign-up" forceRedirectUrl="/" />
    </div>
  );
}
