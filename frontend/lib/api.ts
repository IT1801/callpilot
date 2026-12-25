export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly body: unknown = null,
  ) {
    super(message);
  }
}

const SIGN_IN_PATH = "/sign-in";

type RequestOptions = {
  method?: "GET" | "POST";
  body?: unknown;
  redirectOnUnauthorized?: boolean;
};

function errorMessageFrom(payload: unknown, fallback: string): string {
  const detail = (payload as { detail?: unknown } | null)?.detail;
  return typeof detail === "string" ? detail : fallback;
}

function requestBody(body: unknown): RequestInit {
  if (body === undefined) return {};
  if (body instanceof FormData) return { body };
  return { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, redirectOnUnauthorized = true } = options;
  const response = await fetch(`/api${path}`, { method, ...requestBody(body) });
  if (response.status === 401 && redirectOnUnauthorized) {
    window.location.replace(SIGN_IN_PATH);
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new ApiError(response.status, errorMessageFrom(payload, response.statusText), payload);
  }
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T);
}

export function apiGet<T>(path: string): Promise<T> {
  return request<T>(path);
}

export function apiPost<T>(path: string, body?: unknown, options?: RequestOptions): Promise<T> {
  return request<T>(path, { ...options, method: "POST", body });
}
