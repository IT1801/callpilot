import { OctagonX, PhoneOff } from "lucide-react";
import Link from "next/link";
import { Button, buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

export function LoadingRows({ count = 6 }: { count?: number }) {
  return (
    <div role="status" aria-label="Loading" className="flex flex-col gap-1 p-3">
      {Array.from({ length: count }, (_, index) => (
        <Skeleton key={index} className="h-8 w-full" />
      ))}
    </div>
  );
}

export function EmptyCalls() {
  return (
    <div className="flex flex-col items-start gap-2 p-6">
      <PhoneOff className="size-6 text-muted-foreground" aria-hidden />
      <h2 className="font-heading text-lg font-semibold">No calls yet</h2>
      <p className="max-w-prose text-sm text-muted-foreground">
        Calls appear here as soon as a customer starts one.
      </p>
      <Link href="/demo-call" className={buttonVariants()}>
        Start a demo call
      </Link>
    </div>
  );
}

export function PanelError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-start gap-2 p-6">
      <p className="flex items-center gap-1.5 text-sm text-danger">
        <OctagonX className="size-3.5" aria-hidden />
        {message}
      </p>
      <Button variant="outline" onClick={onRetry}>
        Retry
      </Button>
    </div>
  );
}
