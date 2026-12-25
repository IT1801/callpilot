import { CircleCheck, CircleDashed, OctagonX, Radio } from "lucide-react";
import type { ComponentType } from "react";
import { Badge } from "@/components/ui/badge";
import type { CampaignStatus } from "@/lib/api-schemas";

type BadgeTone = React.ComponentProps<typeof Badge>["tone"];

const STATUS_STYLES: Record<
  CampaignStatus,
  { tone: BadgeTone; Icon: ComponentType<{ "aria-hidden": boolean }>; label: string }
> = {
  ready: { tone: "neutral", Icon: CircleDashed, label: "Ready" },
  running: { tone: "live", Icon: Radio, label: "Running" },
  stopped: { tone: "warning", Icon: OctagonX, label: "Stopped" },
  finished: { tone: "success", Icon: CircleCheck, label: "Finished" },
};

export function CampaignStatusBadge({ status }: { status: CampaignStatus }) {
  const { tone, Icon, label } = STATUS_STYLES[status];
  return (
    <Badge tone={tone}>
      <Icon aria-hidden />
      {label}
    </Badge>
  );
}
