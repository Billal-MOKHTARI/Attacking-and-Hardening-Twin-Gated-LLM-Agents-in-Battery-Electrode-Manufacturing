import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const button = cva(
  "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/60 disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "bg-accent text-slate-950 hover:bg-accent/85",
        secondary: "bg-panel-2 text-fg border border-border hover:bg-border/60",
        outline: "border border-border bg-transparent hover:bg-panel-2",
        ghost: "hover:bg-panel-2",
        danger: "bg-danger text-white hover:bg-danger/85",
        warn: "bg-warn text-slate-950 hover:bg-warn/85",
        agent: "bg-agent text-white hover:bg-agent/85",
        link: "text-accent underline-offset-4 hover:underline px-0",
      },
      size: { sm: "h-7 px-2.5 text-xs", md: "h-9 px-3.5", lg: "h-10 px-5", icon: "h-8 w-8" },
    },
    defaultVariants: { variant: "default", size: "md" },
  },
);

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof button> {
  asChild?: boolean;
  loading?: boolean;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild, loading, children, disabled, ...props }, ref) => {
    if (asChild) {
      // Slot needs exactly one child element; the loading spinner applies to real buttons only.
      return <Slot ref={ref} className={cn(button({ variant, size }), className)} {...props}>{children}</Slot>;
    }
    const Comp = "button";
    return (
      <Comp ref={ref} className={cn(button({ variant, size }), className)} disabled={disabled || loading} {...props}>
        {loading ? <span className="size-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" /> : null}
        {children}
      </Comp>
    );
  },
);
Button.displayName = "Button";
