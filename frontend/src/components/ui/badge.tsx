import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badge = cva("inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[11px] font-medium leading-none whitespace-nowrap", {
  variants: {
    tone: {
      muted: "border-border bg-panel-2 text-muted",
      ok: "border-ok/40 bg-ok/10 text-ok",
      danger: "border-danger/40 bg-danger/10 text-danger",
      warn: "border-warn/40 bg-warn/10 text-warn",
      info: "border-accent/40 bg-accent/10 text-accent",
      agent: "border-agent/40 bg-agent/10 text-agent",
    },
  },
  defaultVariants: { tone: "muted" },
});

export function Badge({ className, tone, ...p }: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badge>) {
  return <span className={cn(badge({ tone }), className)} {...p} />;
}
