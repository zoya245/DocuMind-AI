/**
 * Auth-token bridge for the plain-fetch API layer.
 *
 * With Clerk, session tokens are obtained from the Clerk hook context
 * (`useAuth().getToken`), which only exists inside React. This module lets
 * the AuthProvider register that getter once; lib/api.ts and any raw
 * fetches then await getAccessToken() without knowing about Clerk.
 */

type TokenGetter = () => Promise<string | null>;

let tokenGetter: TokenGetter = async () => null;

export function setTokenGetter(fn: TokenGetter): void {
  tokenGetter = fn;
}

export function clearTokenGetter(): void {
  tokenGetter = async () => null;
}

/** Resolves the current Clerk session token (JWT), or null when signed out. */
export async function getAccessToken(): Promise<string | null> {
  try {
    return await tokenGetter();
  } catch {
    return null;
  }
}
