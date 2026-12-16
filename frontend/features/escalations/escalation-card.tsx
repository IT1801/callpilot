import { TierBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import type { EscalationCard as EscalationCardData } from "@/lib/api-schemas";
import { formatDuration } from "@/lib/format";
import { cn } from "@/lib/utils";
import { EscalationStatusBadge, URGENCY_BAR_CLASS } from "./escalation-status-badge";
import { liveWaitSeconds } from "./wait-clock";

type EscalationCardProps = {
  escalation: EscalationCardData;
  receivedAtMs: number;
  nowMs: number;
  isSelected: boolean;
  isNew: boolean;
  onSelect: () => void;
};

export function EscalationCard({ escalation, receivedAtMs, nowMs, isSelected, isNew, onSelect }: EscalationCardProps) {
  const waitSeconds = liveWaitSeconds(escalation.waitSeconds, receivedAtMs, nowMs);
  return (
    <li>
      <button
        type="button"
        onClick={onSelect}
        aria-current={isSelected ? "true" : undefined}
        className={cn(
          "flex min-h-[4.5rem] w-full cursor-pointer flex-col gap-1 rounded-lg border border-l-3 bg-surface p-3 text-left transition-colors hover:bg-surface-2",
          URGENCY_BAR_CLASS[escalation.status],
          isSelected && "border-accent bg-surface-3 hover:bg-surface-3",
        )}
      >
        <span className="flex items-start justify-between gap-2">
          <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
            <span className={cn("text-sm", isNew ? "font-semibold" : "font-medium")}>{escalation.customerName}</span>
            <TierBadge tier={escalation.tier} />
            {isNew ? <Badge tone="neutral">New</Badge> : null}
          </span>
          <span className="shrink-0 font-mono text-xs">Waiting {formatDuration(waitSeconds * 1000)}</span>
        </span>
        <span className="truncate text-sm text-muted-foreground" title={escalation.reasonText}>
          {escalation.reasonText}
        </span>
        <span className="flex items-center gap-2">
          <EscalationStatusBadge status={escalation.status} />
          <span className="font-mono text-xs text-muted-foreground">{escalation.maskedAccount}</span>
        </span>
      </button>
    </li>
  );
}
