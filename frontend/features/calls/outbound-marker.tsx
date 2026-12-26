import { PhoneOutgoing } from "lucide-react";
import { cn } from "@/lib/utils";

export function OutboundMarker({ campaignName, className }: { campaignName: string; className?: string }) {
  const fullText = `Outbound reminder · ${campaignName}`;
  return (
    <span className={cn("flex items-center gap-1 text-xs text-muted-foreground", className)}>
      <PhoneOutgoing className="size-3 shrink-0" aria-hidden />
      <span className="truncate" title={fullText}>
        {fullText}
      </span>
    </span>
  );
}
