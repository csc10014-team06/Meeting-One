// fetch wrapper: same-origin /api/v1 (Vite proxy in dev, FastAPI in the demo), session cookie, error body -> ApiError.
import { t } from "@/i18n";
export const API = "/api/v1";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

async function toError(res: Response): Promise<ApiError> {
  try {
    const b = await res.json();
    if (b?.error) return new ApiError(res.status, b.error.code, b.error.message, b.error.details ?? {});
  } catch {
    /* not JSON */
  }
  return new ApiError(res.status, res.status >= 500 ? "internal_error" : "invalid_request", res.statusText || "error");
}

type Opts = { method?: string; json?: unknown; form?: FormData; signal?: AbortSignal; query?: Record<string, unknown> };

export function url(path: string, query?: Record<string, unknown>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  const s = q.toString();
  return `${API}${path}${s ? `?${s}` : ""}`;
}

/** Called when a request answers 401 (session expired or revoked by a password change); RequireAuth sets it. */
let onUnauthenticated: (() => void) | null = null;
export function setUnauthenticatedHandler(fn: (() => void) | null): void {
  onUnauthenticated = fn;
}

export async function api<T>(path: string, o: Opts = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | undefined;
  if (o.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(o.json);
  } else if (o.form) body = o.form;
  let res: Response;
  try {
    res = await fetch(url(path, o.query), {
      method: o.method ?? (body ? "POST" : "GET"),
      headers,
      body,
      credentials: "same-origin",
      signal: o.signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "network_error", t.common.networkError);
  }
  // a wrong password on /auth/login is also 401: that one stays on the form
  if (res.status === 401 && !path.startsWith("/auth/")) onUnauthenticated?.();
  if (!res.ok) throw await toError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Multipart upload with progress (fetch cannot report upload progress). */
export function uploadWithProgress<T>(path: string, form: FormData, onProgress: (frac: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url(path));
    xhr.withCredentials = true;
    xhr.setRequestHeader("Accept", "application/json");
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onerror = () => reject(new ApiError(0, "network_error", t.common.networkError));
    xhr.onload = () => {
      let b: any = null;
      try {
        b = JSON.parse(xhr.responseText);
      } catch {
        /* empty */
      }
      if (xhr.status >= 200 && xhr.status < 300) return resolve(b as T);
      const e = b?.error;
      reject(new ApiError(xhr.status, e?.code ?? "internal_error", e?.message ?? "upload failed", e?.details ?? {}));
    };
    xhr.send(form);
  });
}

/** GET a file (e.g. the Markdown export) as a Blob; errors become ApiError like api(). The server's
 * Content-Disposition file name is returned so the saved file keeps it. */
export async function fetchFile(path: string, query?: Record<string, unknown>): Promise<{ blob: Blob; fileName: string | null }> {
  let res: Response;
  try {
    res = await fetch(url(path, query), { credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "network_error", t.common.networkError);
  }
  if (!res.ok) throw await toError(res);
  const cd = res.headers.get("Content-Disposition") ?? "";
  const fileName = /filename="([^"]+)"/.exec(cd)?.[1] ?? null;
  return { blob: await res.blob(), fileName };
}
