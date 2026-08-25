"use client";

import {
  createContext,
  useContext,
  useEffect,
  useMemo,
} from "react";
import { useRouter } from "next/navigation";
import {
  useAuth as useClerkAuth,
  useClerk,
  useUser,
} from "@clerk/nextjs";
import { setTokenGetter, clearTokenGetter } from "@/lib/auth";

interface User {
  id: string;
  username: string;
}

interface AuthContextValue {
  user: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  /** Sends the user to the Clerk sign-in screen. */
  login: () => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

/**
 * Adapter over Clerk that preserves the app's original useAuth() contract
 * (user / isAuthenticated / isLoading / login / logout), so feature
 * components stay untouched. Also bridges Clerk's token getter into the
 * plain-fetch API layer (lib/api.ts).
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  const { isLoaded, isSignedIn, getToken, userId } = useClerkAuth();
  const { user: clerkUser } = useUser();
  const { signOut } = useClerk();
  const router = useRouter();

  useEffect(() => {
    setTokenGetter(getToken);
    return () => clearTokenGetter();
  }, [getToken]);

  const value = useMemo<AuthContextValue>(() => {
    const username =
      clerkUser?.username ??
      clerkUser?.firstName ??
      clerkUser?.primaryEmailAddress?.emailAddress.split("@")[0] ??
      "you";

    return {
      user: isSignedIn && userId ? { id: userId, username } : null,
      isAuthenticated: !!isSignedIn,
      isLoading: !isLoaded,
      login: () => router.push("/login"),
      logout: async () => {
        await signOut({ redirectUrl: "/login" });
      },
    };
  }, [isLoaded, isSignedIn, userId, clerkUser, signOut, router]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
