import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/shared/lib/cn";

const badgeVariants = cva("inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold", {
  variants: {
    variant: {
      default: "bg-primary/15 text-primary",
      success: "bg-success/15 text-success",
      warning: "bg-warning/15 text-warning",
      destructive: "bg-destructive/15 text-destructive",
      muted: "bg-muted text-muted-foreground",
    },
  },
  defaultVariants: { variant: "default" },
});

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement>, VariantProps<typeof badgeVariants> {}
export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}

/** Maps the backend's confidence grade ("high"/"mid"/"low"/"ref"/"na") to a Badge variant + label. */
export function ConfidenceBadge({ grade }: { grade: string }) {
  const map: Record<string, { variant: BadgeProps["variant"]; label: string }> = {
    high: { variant: "success", label: "High" },
    mid: { variant: "warning", label: "Medium" },
    low: { variant: "warning", label: "Low" },
    ref: { variant: "muted", label: "Reference" },
    na: { variant: "muted", label: "N/A" },
  };
  const m = map[grade] ?? map.na;
  return <Badge variant={m.variant}>{m.label}</Badge>;
}
