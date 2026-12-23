import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "@/lib/utils"

const badgeVariants = cva(
  "inline-flex h-5 w-fit shrink-0 items-center gap-1 rounded-sm border px-1.5 text-2xs font-medium tracking-[0.04em] whitespace-nowrap uppercase [&>svg]:size-3 [&>svg]:shrink-0",
  {
    variants: {
      tone: {
        neutral: "border-border-strong bg-surface-2 text-muted-foreground",
        live: "border-live/25 bg-live-tint text-live",
        success: "border-success/25 bg-success-tint text-success",
        warning: "border-warning/25 bg-warning-tint text-warning",
        danger: "border-danger/25 bg-danger-tint text-danger",
        urgent: "border-urgent/25 bg-urgent-tint text-urgent",
        t0: "border-t0/25 bg-t0-tint text-t0",
        t1: "border-t1/25 bg-t1-tint text-t1",
        t2: "border-t2/25 bg-t2-tint text-t2",
      },
    },
    defaultVariants: {
      tone: "neutral",
    },
  }
)

function Badge({
  className,
  tone,
  ...props
}: React.ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return (
    <span
      data-slot="badge"
      className={cn(badgeVariants({ tone }), className)}
      {...props}
    />
  )
}

export { Badge, badgeVariants }
