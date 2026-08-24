const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

let accessToken: string | null = null;
let refreshToken: string | null = null;
let refreshPromise: Promise<string> | null = null;

export function getAccessToken(): string | null {
  return accessToken;
}

export function setTokens(access: string, refresh: string): void {
  accessToken = access;
  refreshToken = refresh;
  if (typeof window !== "undefined") {
    localStorage.setItem("access_token", access);
    localStorage.setItem("refresh_token", refresh);
  }
}

export function clearTokens(): void {
  accessToken = null;
  refreshToken = null;
  if (typeof window !== "undefined") {
    localStorage.removeItem("access_token");
    localStorage.removeItem("refresh_token");
    localStorage.removeItem("user");
  }
}

/**
 * Blacklist the current refresh token server-side, then clear all local state.
 * Always clears tokens locally even if the server call fails (e.g. token
 * already expired or server unreachable), so the user is never stuck logged-in
 * on the client side.
 */
export async function logout(): Promise<void> {
  const tokenToBlacklist = refreshToken;
  // Clear client-side state immediately so UI reflects logout right away
  clearTokens();

  if (tokenToBlacklist) {
    try {
      await fetch(`${API_BASE}/auth/logout/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh: tokenToBlacklist }),
      });
      // We intentionally ignore non-200 responses here: if the token is
      // already expired/blacklisted the server will return 400, which is fine.
    } catch {
      // Network error — token will expire naturally; client is already logged out.
    }
  }
}

export function restoreTokens(): { access: string | null; refresh: string | null } {
  if (typeof window === "undefined") return { access: null, refresh: null };
  const access = localStorage.getItem("access_token");
  const refresh = localStorage.getItem("refresh_token");
  accessToken = access;
  refreshToken = refresh;
  return { access, refresh };
}

export function isAuthenticated(): boolean {
  return accessToken !== null;
}

export async function refreshAccessToken(): Promise<string> {
  if (!refreshToken) throw new Error("No refresh token");

  if (refreshPromise) return refreshPromise;

  refreshPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/refresh/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh: refreshToken }),
      });

      if (!res.ok) throw new Error("Refresh failed");

      const data = await res.json();
      accessToken = data.access;
      if (typeof window !== "undefined") {
        localStorage.setItem("access_token", data.access);
      }
      return data.access;
    } catch {
      clearTokens();
      throw new Error("Refresh failed");
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}
