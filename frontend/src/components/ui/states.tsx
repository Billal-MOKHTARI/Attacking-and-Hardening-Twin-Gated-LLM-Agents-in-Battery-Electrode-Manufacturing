import * as React from "react";
import { AlertTriangle, Inbox } from "lucide-react";
import { cn } from "@/lib/utils";

export function Loading({ label = "Loading", className }: { label?: string; className?: string }) {
  return (
    <div className={cn("flex items-center gap-2 p-6 text-sm text-muted", className)}>
      <span className="size-4 animate-spin rounded-full border-2 border-accent border-t-transparent" />
      {label}
    </div>
  );
}

export function Empty({ title, body, action, icon }: { title: string; body?: React.ReactNode; action?: React.ReactNode; icon?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-border p-8 text-center">
      <div className="text-muted">{icon ?? <Inbox className="size-6" />}</div>
      <p className="text-sm font-medium">{title}</p>
      {body ? <p className="max-w-md text-xs text-muted">{body}</p> : null}
      {action}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  const msg = error instanceof Error ? error.message : String(error);
  return (
    <div className="flex items-start gap-3 rounded-lg border border-danger/40 bg-danger/5 p-4 text-sm">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-danger" />
      <div className="space-y-1">
        <p className="font-medium text-danger">Something went wrong</p>
        <p className="text-xs text-muted break-words">{msg}</p>
        {retry ? <button className="text-xs text-accent underline" onClick={retry}>Try again</button> : null}
      </div>
    </div>
  );
}

export function Stat({ label, value, sub, tone, icon }: { label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: "ok" | "danger" | "warn" | "accent" | "agent"; icon?: React.ReactNode }) {
  const col = tone ? { ok: "text-ok", danger: "text-danger", warn: "text-warn", accent: "text-accent", agent: "text-agent" }[tone] : "text-fg";
  return (
    <div className="rounded-xl border border-border bg-panel p-3.5">
      <div className="flex items-center justify-between text-xs text-muted">{label}{icon}</div>
      <div className={cn("mono mt-1 text-2xl font-semibold", col)}>{value}</div>
      {sub ? <div className="mt-0.5 text-[11px] text-muted">{sub}</div> : null}
    </div>
  );
}

export function KV({ k, v, mono }: { k: React.ReactNode; v: React.ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-border/50 py-1 text-xs last:border-0">
      <span className="text-muted">{k}</span>
      <span className={cn("text-right text-fg", mono && "mono")}>{v}</span>
    </div>
  );
}

export function Section({ title, desc, actions, children, className }: { title: string; desc?: React.ReactNode; actions?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={cn("space-y-3", className)}>
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold">{title}</h2>
          {desc ? <p className="text-xs text-muted">{desc}</p> : null}
        </div>
        {actions}
      </div>
      {children}
    </section>
  );
}
