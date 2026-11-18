import * as React from "react";
import * as SwitchP from "@radix-ui/react-switch";
import * as CheckboxP from "@radix-ui/react-checkbox";
import * as SliderP from "@radix-ui/react-slider";
import * as LabelP from "@radix-ui/react-label";
import * as SelectP from "@radix-ui/react-select";
import { Check, ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(({ className, ...p }, ref) => (
  <input ref={ref} className={cn("h-9 w-full rounded-md border border-border bg-panel-2 px-2.5 text-sm text-fg placeholder:text-muted/70 focus:outline-none focus:ring-2 focus:ring-accent/50 disabled:opacity-50", className)} {...p} />
));
Input.displayName = "Input";

export const Textarea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(({ className, ...p }, ref) => (
  <textarea ref={ref} className={cn("w-full rounded-md border border-border bg-panel-2 p-2.5 text-sm text-fg focus:outline-none focus:ring-2 focus:ring-accent/50", className)} {...p} />
));
Textarea.displayName = "Textarea";

export function Label({ className, ...p }: React.ComponentProps<typeof LabelP.Root>) {
  return <LabelP.Root className={cn("text-xs font-medium text-muted", className)} {...p} />;
}

export function Switch({ className, ...p }: React.ComponentProps<typeof SwitchP.Root>) {
  return (
    <SwitchP.Root className={cn("relative h-5 w-9 shrink-0 rounded-full border border-border bg-panel-2 transition-colors data-[state=checked]:bg-accent", className)} {...p}>
      <SwitchP.Thumb className="block size-4 translate-x-0.5 rounded-full bg-fg shadow transition-transform data-[state=checked]:translate-x-[18px] data-[state=checked]:bg-slate-950" />
    </SwitchP.Root>
  );
}

export function Checkbox({ className, ...p }: React.ComponentProps<typeof CheckboxP.Root>) {
  return (
    <CheckboxP.Root className={cn("flex size-4 shrink-0 items-center justify-center rounded border border-border bg-panel-2 data-[state=checked]:border-accent data-[state=checked]:bg-accent", className)} {...p}>
      <CheckboxP.Indicator><Check className="size-3 text-slate-950" strokeWidth={3} /></CheckboxP.Indicator>
    </CheckboxP.Root>
  );
}

export function Slider({ className, ...p }: React.ComponentProps<typeof SliderP.Root>) {
  return (
    <SliderP.Root className={cn("relative flex h-5 w-full touch-none select-none items-center", className)} {...p}>
      <SliderP.Track className="relative h-1.5 grow overflow-hidden rounded-full bg-panel-2"><SliderP.Range className="absolute h-full bg-accent" /></SliderP.Track>
      <SliderP.Thumb className="block size-4 rounded-full border-2 border-accent bg-panel shadow focus:outline-none" aria-label="value" />
    </SliderP.Root>
  );
}

export function Select({ value, onValueChange, options, placeholder, className, disabled }: {
  value?: string; onValueChange: (v: string) => void; options: { value: string; label: string; disabled?: boolean }[];
  placeholder?: string; className?: string; disabled?: boolean;
}) {
  return (
    <SelectP.Root value={value} onValueChange={onValueChange} disabled={disabled}>
      <SelectP.Trigger className={cn("inline-flex h-9 w-full items-center justify-between gap-2 rounded-md border border-border bg-panel-2 px-2.5 text-sm text-fg focus:outline-none focus:ring-2 focus:ring-accent/50 disabled:opacity-50", className)}>
        <SelectP.Value placeholder={placeholder} />
        <SelectP.Icon><ChevronDown className="size-4 text-muted" /></SelectP.Icon>
      </SelectP.Trigger>
      <SelectP.Portal>
        <SelectP.Content position="popper" sideOffset={4} className="z-50 max-h-80 min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-md border border-border bg-panel shadow-xl">
          <SelectP.Viewport className="p-1">
            {options.map((o) => (
              <SelectP.Item key={o.value} value={o.value} disabled={o.disabled} className="relative flex cursor-pointer select-none items-center rounded px-2 py-1.5 pl-7 text-sm text-fg outline-none data-[disabled]:opacity-40 data-[highlighted]:bg-panel-2">
                <SelectP.ItemIndicator className="absolute left-2"><Check className="size-3.5 text-accent" /></SelectP.ItemIndicator>
                <SelectP.ItemText>{o.label}</SelectP.ItemText>
              </SelectP.Item>
            ))}
          </SelectP.Viewport>
        </SelectP.Content>
      </SelectP.Portal>
    </SelectP.Root>
  );
}

export function Field({ label, hint, children, className }: { label: string; hint?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("space-y-1", className)}>
      <Label>{label}</Label>
      {children}
      {hint ? <p className="text-[11px] text-muted">{hint}</p> : null}
    </div>
  );
}
