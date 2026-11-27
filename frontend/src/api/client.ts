/**
 * Central HTTP client for the NEXUS backend (T10 API).
 *
 * - Every call goes to ``/api/...`` (proxied to FastAPI by Vite in development); no API key or secret is
 *   ever handled by the frontend.
 * - The selected demo identity is sent as ``X-User-Id``. The backend validates it on every request; the
 *   frontend never decides permissions on its own (it only hides what the user cannot use).
 * - Errors are normalised into ``ApiError`` from the backend's consistent body
 *   ``{error_code, message, details?, run_id?}``; network failures become ``network_error``.
 */

export const API_BASE = "/api";

export interface ErrorBody {
  error_code: string;
  message: string;
  details?: Array<Record<string, unknown>>;
  run_id?: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Array<Record<string, unknown>>;
  readonly runId: string | null;
  readonly retryAfterS: number | null;

  constructor(status: number, code: string, message: string, extra: {
    details?: Array<Record<string, unknown>>;
    runId?: string | null;
    retryAfterS?: number | null;
  } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = extra.details ?? [];
    this.runId = extra.runId ?? null;
    this.retryAfterS = extra.retryAfterS ?? null;
  }

  get isUnauthenticated(): boolean {
    return this.status === 401;
  }
}

type IdentityGetter = () => string | null;
type UnauthenticatedHandler = (error: ApiError) => void;

let getIdentity: IdentityGetter = () => null;
let onUnauthenticated: UnauthenticatedHandler = () => undefined;

/** Wired by the IdentityProvider; keeps this module free of React. */
export function configureClient(options: { identity: IdentityGetter; onUnauthenticated: UnauthenticatedHandler }) {
  getIdentity = options.identity;
  onUnauthenticated = options.onUnauthenticated;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH";
  json?: unknown;
  form?: FormData;
  query?: Record<string, string | number | boolean | null | undefined>;
  signal?: AbortSignal;
  /** Send a specific identity instead of the stored one (used to verify a selection before storing it). */
  identity?: string | null;
  /** Do not trigger the global sign-out on 401 (e.g. while verifying a typed-in identity). */
  quiet401?: boolean;
}

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
  }
  const qs = params.toString();
  return `${API_BASE}${path}${qs ? `?${qs}` : ""}`;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const identity = options.identity !== undefined ? options.identity : getIdentity();
  if (identity) headers["X-User-Id"] = identity;
  let body: BodyInit | undefined;
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  } else if (options.form) {
    body = options.form; // the browser sets the multipart boundary
  }

  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), {
      method: options.method ?? (body ? "POST" : "GET"),
      headers,
      body,
      signal: options.signal,
    });
  } catch (cause) {
    if ((cause as Error)?.name === "AbortError") throw cause;
    throw new ApiError(0, "network_error", "The NEXUS backend could not be reached. Check that it is running.");
  }

  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (response.ok) return data as T;

  const err = (data && typeof data === "object" ? data : {}) as Partial<ErrorBody>;
  const retryAfter = Number(response.headers.get("Retry-After"));
  const error = new ApiError(
    response.status,
    err.error_code ?? (response.status >= 500 ? "server_error" : "request_failed"),
    err.message ?? `The request failed (HTTP ${response.status}).`,
    { details: err.details, runId: err.run_id ?? null, retryAfterS: Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : null },
  );
  if (error.isUnauthenticated && !options.quiet401) onUnauthenticated(error);
  throw error;
}
