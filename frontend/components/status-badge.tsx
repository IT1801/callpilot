import { Ban, CircleCheck, PhoneMissed, Radio, ShieldCheck, ShieldHalf, ShieldOff, TriangleAlert } from "lucide-react";
import type { ComponentType } from "react";
import { Badge } from "@/components/ui/badge";
import type { CallStatus, Tier } from "@/lib/api-schemas";

type BadgeTone = React.ComponentProps<typeof Badge>["tone"];

type BadgeStyle = { tone: BadgeTone; Icon: ComponentType<{ "aria-hidden": boolean }>; label: string };

const STATUS_STYLES: Record<Exclude<CallStatus, "LIVE">, BadgeStyle> = {
  Completed: { tone: "success", Icon: CircleCheck, label: "Completed" },
  "Consent refused": { tone: "warning", Icon: TriangleAlert, label: "Consent refused" },
  Abandoned: { tone: "danger", Icon: PhoneMissed, label: "Abandoned" },
};

const TIER_STYLES: Record<Tier, BadgeStyle> = {
  T0: { tone: "t0", Icon: ShieldOff, label: "T0 Unverified" },
  T1: { tone: "t1", Icon: ShieldHalf, label: "T1 Basic" },
  T2: { tone: "t2", Icon: ShieldCheck, label: "T2 Verified" },
};

export function LiveDot() {
  return (
    <span className="relative inline-flex size-2" aria-hidden="true">
      <span className="live-ring absolute inset-0 animate-live-ring rounded-full bg-live" />
      <span className="relative size-2 rounded-full bg-live" />
    </span>
  );
}

export function StatusBadge({ status, elapsed }: { status: CallStatus; elapsed?: string }) {
  if (status === "LIVE") {
    return (
      <Badge tone="live">
        <LiveDot />
        <Radio aria-hidden />
        LIVE
        {elapsed ? <span className="font-mono normal-case">{elapsed}</span> : null}
      </Badge>
    );
  }
  const { tone, Icon, label } = STATUS_STYLES[status] ?? { tone: "neutral", Icon: Ban, label: status };
  return (
    <Badge tone={tone}>
      <Icon aria-hidden />
      {label}
    </Badge>
  );
}

export function TierBadge({ tier }: { tier: Tier }) {
  const { tone, Icon, label } = TIER_STYLES[tier];
  return (
    <Badge tone={tone}>
      <Icon aria-hidden />
      {label}
    </Badge>
  );
}
