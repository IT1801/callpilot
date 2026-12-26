import { PhoneOff, Scale } from "lucide-react";
import type { ComponentType } from "react";
import { Badge } from "@/components/ui/badge";
import type { EscalationReason } from "@/lib/api-schemas";

type ReasonStyle = { Icon: ComponentType<{ "aria-hidden": boolean }>; label: string };

const FOLLOW_UP_REASONS: Partial<Record<EscalationReason, ReasonStyle>> = {
  dispute: { Icon: Scale, label: "Dispute" },
  stop_calling: { Icon: PhoneOff, label: "Stop calling" },
};

export function FollowUpReasonBadge({ reason }: { reason: EscalationReason }) {
  const style = FOLLOW_UP_REASONS[reason];
  if (!style) return null;
  return (
    <Badge tone="warning">
      <style.Icon aria-hidden />
      {style.label}
    </Badge>
  );
}
