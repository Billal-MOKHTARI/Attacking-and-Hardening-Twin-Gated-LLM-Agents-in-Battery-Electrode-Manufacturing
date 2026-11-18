import { useUI } from "@/store/ui";

export function sessionToken(): string {
  const m = document.querySelector('meta[name="elas-token"]') as HTMLMetaElement | null;
  return m?.content ?? (import.meta.env.VITE_ELAS_TOKEN as string | undefined) ?? "";
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(method: string, url: string, body?: unknown, quiet = false): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-ELAS-Token"] = sessionToken();
  let res: Response;
  try {
    res = await fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch (e) {
    const msg = "The backend is not reachable. Is start.sh still running?";
    if (!quiet) useUI.getState().toast({ tone: "danger", title: "Connection error", body: msg });
    throw new ApiError(0, msg);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch { /* not json */ }
    if (!quiet) useUI.getState().toast({ tone: "danger", title: `${method} ${url.split("?")[0]} failed (${res.status})`, body: detail });
    throw new ApiError(res.status, detail);
  }
  const ct = res.headers.get("content-type") ?? "";
  if (ct.includes("application/json")) return (await res.json()) as T;
  return (await res.text()) as unknown as T;
}

export const api = {
  get: <T = any>(url: string, quiet = false) => request<T>("GET", url, undefined, quiet),
  post: <T = any>(url: string, body?: unknown, quiet = false) => request<T>("POST", url, body ?? {}, quiet),
  put: <T = any>(url: string, body?: unknown) => request<T>("PUT", url, body ?? {}),
  patch: <T = any>(url: string, body?: unknown) => request<T>("PATCH", url, body ?? {}),
  del: <T = any>(url: string) => request<T>("DELETE", url),
};

export async function postBlob(url: string, body: unknown): Promise<Blob> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-ELAS-Token": sessionToken() },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail; } catch { /* ignore */ }
    throw new ApiError(res.status, detail);
  }
  return res.blob();
}

export function download(url: string) {
  const a = document.createElement("a");
  a.href = url;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
}
