import * as React from "react";
import * as DialogP from "@radix-ui/react-dialog";
import * as TabsP from "@radix-ui/react-tabs";
import * as TooltipP from "@radix-ui/react-tooltip";
import * as ProgressP from "@radix-ui/react-progress";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";

export function Dialog({ open, onOpenChange, title, description, children, wide }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: string; description?: string; children: React.ReactNode; wide?: boolean;
}) {
  return (
    <DialogP.Root open={open} onOpenChange={onOpenChange}>
      <DialogP.Portal>
        <DialogP.Overlay className="fixed inset-0 z-40 bg-black/60 backdrop-blur-[1px]" />
        <DialogP.Content className={cn("fixed left-1/2 top-1/2 z-50 max-h-[88vh] w-[92vw] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-xl border border-border bg-panel p-5 shadow-2xl", wide ? "max-w-5xl" : "max-w-lg")}>
          <div className="mb-3 flex items-start justify-between gap-4">
            <div>
              <DialogP.Title className="text-base font-semibold">{title}</DialogP.Title>
              {description ? <DialogP.Description className="mt-1 text-xs text-muted">{description}</DialogP.Description> : <DialogP.Description className="sr-only">{title}</DialogP.Description>}
            </div>
            <DialogP.Close className="rounded p-1 text-muted hover:bg-panel-2" aria-label="Close"><X className="size-4" /></DialogP.Close>
          </div>
          {children}
        </DialogP.Content>
      </DialogP.Portal>
    </DialogP.Root>
  );
}

export const Tabs = TabsP.Root;
export function TabsList({ className, ...p }: React.ComponentProps<typeof TabsP.List>) {
  return <TabsP.List className={cn("inline-flex items-center gap-0.5 rounded-lg border border-border bg-panel-2 p-0.5", className)} {...p} />;
}
export function TabsTrigger({ className, ...p }: React.ComponentProps<typeof TabsP.Trigger>) {
  return <TabsP.Trigger className={cn("inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium text-muted transition-colors hover:text-fg data-[state=active]:bg-panel data-[state=active]:text-fg data-[state=active]:shadow-sm [&_svg]:size-3.5", className)} {...p} />;
}
export function TabsContent({ className, ...p }: React.ComponentProps<typeof TabsP.Content>) {
  return <TabsP.Content className={cn("mt-3 focus-visible:outline-none", className)} {...p} />;
}

export function Tip({ content, children }: { content: React.ReactNode; children: React.ReactNode }) {
  return (
    <TooltipP.Provider delayDuration={250}>
      <TooltipP.Root>
        <TooltipP.Trigger asChild>{children}</TooltipP.Trigger>
        <TooltipP.Portal>
          <TooltipP.Content sideOffset={6} className="z-50 max-w-xs rounded-md border border-border bg-panel px-2 py-1 text-xs text-fg shadow-lg">{content}</TooltipP.Content>
        </TooltipP.Portal>
      </TooltipP.Root>
    </TooltipP.Provider>
  );
}

export function Progress({ value, className, tone = "accent" }: { value: number; className?: string; tone?: "accent" | "warn" | "danger" | "ok" }) {
  const col = { accent: "bg-accent", warn: "bg-warn", danger: "bg-danger", ok: "bg-ok" }[tone];
  return (
    <ProgressP.Root className={cn("relative h-2 w-full overflow-hidden rounded-full bg-panel-2", className)} value={value}>
      <ProgressP.Indicator className={cn("h-full transition-all", col)} style={{ width: `${Math.max(0, Math.min(100, value))}%` }} />
    </ProgressP.Root>
  );
}
