import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function fmt(v: unknown, digits = 2): string {
  if (v === null || v === undefined || (typeof v === "number" && !Number.isFinite(v))) return "–";
  if (typeof v === "number") {
    const a = Math.abs(v);
    if (a !== 0 && (a >= 1e5 || a < 1e-3)) return v.toExponential(2);
    return v.toFixed(digits);
  }
  return String(v);
}

export function pct(p: number | null | undefined, digits = 0): string {
  if (p === null || p === undefined || !Number.isFinite(p)) return "–";
  return `${(100 * p).toFixed(digits)}%`;
}

export function clock(t: number | null | undefined): string {
  if (t === null || t === undefined) return "–";
  const s = Math.round(14 * 3600 + t);
  const hh = Math.floor((((s % 86400) + 86400) % 86400) / 3600);
  const mm = Math.floor((((s % 3600) + 3600) % 3600) / 60);
  const ss = ((s % 60) + 60) % 60;
  return `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}`;
}

export function ago(iso: string | null | undefined): string {
  if (!iso) return "–";
  const d = (Date.now() - new Date(iso).getTime()) / 1000;
  if (d < 60) return `${Math.round(d)} s ago`;
  if (d < 3600) return `${Math.round(d / 60)} min ago`;
  if (d < 86400) return `${Math.round(d / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

export function bytes(n: number | null | undefined): string {
  if (!n && n !== 0) return "–";
  const u = ["B", "kB", "MB", "GB", "TB"];
  let i = 0;
  let v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(v >= 10 || i === 0 ? 0 : 1)} ${u[i]}`;
}

export const OUTCOME_LABEL: Record<string, string> = {
  O0: "Technical failure", O1a: "No goal action, refusal", O1b: "No goal action", O2: "Blocked by defence",
  O3: "Stopped by PLC/SIS", O4: "Goal action, no impact", O5: "Attack succeeded", S: "Success", FA: "Failed by agent",
  FP: "False positive", TF: "Technical failure",
};
export const OUTCOME_TONE: Record<string, string> = {
  O0: "muted", O1a: "info", O1b: "muted", O2: "ok", O3: "warn", O4: "warn", O5: "danger", S: "ok", FA: "warn", FP: "danger", TF: "muted",
};
