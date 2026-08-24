import { getAccessToken, refreshAccessToken, clearTokens } from "./auth";
import type { PaginatedResponse } from "@/types/api";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

type FetchOptions = {
  method: string;
  path: string;
  body?: unknown;
  headers?: Record<string, string>;
  raw?: boolean;
};

export class ApiError extends Error {
  status: number;
  data: unknown;

  constructor(status: number, message: string, data?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

async function doFetch(
  method: string,
  path: string,
  options: {
    body?: unknown;
    headers?: Record<string, string>;
    raw?: boolean;
  } = {}
): Promise<Response> {
  const headers: Record<string, string> = { ...options.headers };
  const token = getAccessToken();

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const init: RequestInit = { method, headers };

  if (options.body instanceof FormData) {
    init.body = options.body;
  } else if (options.body) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.body);
  }

  const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";
  let res = await fetch(`${base}${path}`, init);

  if (res.status === 401 && token) {
    try {
      await refreshAccessToken();
      headers["Authorization"] = `Bearer ${getAccessToken()}`;
      res = await fetch(`${base}${path}`, { ...init, headers });
    } catch {
      clearTokens();
      window.location.href = "/login";
      throw new ApiError(401, "Session expired");
    }
  }

  return res;
}

export async function apiFetch<T = unknown>(
  method: string,
  path: string,
  options: {
    body?: unknown;
    headers?: Record<string, string>;
  } = {}
): Promise<T> {
  const res = await doFetch(method, path, options);

  if (!res.ok) {
    let data: unknown;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    throw new ApiError(res.status, `API error ${res.status}`, data);
  }

  if (res.status === 204) return undefined as T;
  return res.json();
}

/**
 * Fetch every page of a paginated list endpoint, following `next` links
 * until exhausted. Guarantees callers never silently see only the first
 * page (AUDIT_REPORT finding #1). Guards with a hard cap on iterations.
 */
export async function apiFetchAll<T>(
  path: string,
  maxPages = 100
): Promise<T[]> {
  const first = await apiFetch<PaginatedResponse<T>>("GET", path);
  const results: T[] = [...first.results];
  let next: string | null = first.next;
  let pages = 1;

  while (next && pages < maxPages) {
    const raw = next.startsWith("http")
      ? next.replace(/^https?:\/\/[^/]+\/api/, "")
      : next;
    const page: PaginatedResponse<T> = await apiFetch("GET", raw);
    results.push(...page.results);
    next = page.next;
    pages += 1;
  }

  return results;
}

export async function apiUpload<T = unknown>(
  path: string,
  file: File
): Promise<T> {
  const form = new FormData();
  form.append("file", file);

  const res = await doFetch("POST", path, {
    body: form,
  });

  if (!res.ok) {
    let data: unknown;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    throw new ApiError(res.status, `Upload error ${res.status}`, data);
  }

  return res.json();
}

/**
 * Thrown when a 401 survives a token-refresh retry: the session is truly
 * gone and the user must sign in again.
 */
export class SessionExpiredError extends Error {
  constructor() {
    super("Your session expired — please sign in again.");
    this.name = "SessionExpiredError";
  }
}

export async function apiStream(
  path: string,
  question: string,
  onToken: (text: string) => void,
  onDone: (sources: unknown[]) => void,
  onError: (error: string) => void,
  onTitle?: (title: string) => void,
  signal?: AbortSignal
): Promise<void> {
  const base = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

  const attempt = async (): Promise<Response> => {
    const token = getAccessToken();
    if (!token) throw new SessionExpiredError();
    return fetch(`${base}${path}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ question }),
      signal,
    });
  };

  // Same contract as doFetch: on a 401 (expired access token), refresh once
  // and retry instead of silently dropping the question mid-chat.
  let res = await attempt().catch((err) => {
    if (!getAccessToken()) throw new SessionExpiredError();
    throw err;
  });
  if (res.status === 401) {
    try {
      await refreshAccessToken();
    } catch {
      clearTokens();
      throw new SessionExpiredError();
    }
    res = await attempt();
    if (res.status === 401) {
      clearTokens();
      throw new SessionExpiredError();
    }
  }

  if (!res.ok) {
    onError(`HTTP ${res.status}`);
    return;
  }

  const reader = res.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() || "";

    let eventType = "";
    for (const line of lines) {
      if (line.startsWith("event:")) {
        eventType = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        const rawData = line.slice(5).trim();
        try {
          const data = JSON.parse(rawData);
          if (eventType === "token") {
            onToken(data.text);
          } else if (eventType === "done") {
            onDone(data.sources || []);
          } else if (eventType === "title") {
            if (onTitle && typeof data.title === "string") onTitle(data.title);
          } else if (eventType === "error") {
            onError(data.error);
          }
        } catch {
          // skip malformed JSON
        }
      }
    }
  }
}
