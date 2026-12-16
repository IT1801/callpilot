import { CircleCheck, Clock, Headset, PhoneMissed } from "lucide-react";
import type { ComponentType } from "react";
import { Badge } from "@/components/ui/badge";
import type { EscalationStatus } from "@/lib/api-schemas";

type BadgeTone = React.ComponentProps<typeof Badge>["tone"];

type StatusStyle = { tone: BadgeTone; Icon: ComponentType<{ "aria-hidden": boolean }>; label: string };

export const URGENCY_BAR_CLASS: Record<EscalationStatus, string> = {
  waiting: "border-l-border-strong",
  callback_needed: "border-l-warning",
  taken_over: "border-l-live",
  resolved: "border-l-success",
};

const STATUS_STYLES: Record<EscalationStatus, StatusStyle> = {
  waiting: { tone: "neutral", Icon: Clock, label: "Waiting" },
  callback_needed: { tone: "warning", Icon: PhoneMissed, label: "Callback needed" },
  taken_over: { tone: "live", Icon: Headset, label: "Taken over" },
  resolved: { tone: "success", Icon: CircleCheck, label: "Resolved" },
};

export function EscalationStatusBadge({ status }: { status: EscalationStatus }) {
  const { tone, Icon, label } = STATUS_STYLES[status];
  return (
    <Badge tone={tone}>
      <Icon aria-hidden />
      {label}
    </Badge>
  );
}
