import { Ban, CircleCheck, OctagonX, PhoneCall, PhoneMissed } from "lucide-react";
import type { ComponentType } from "react";
import { Badge } from "@/components/ui/badge";
import type { CampaignDetail, CampaignOutcomeCounts } from "@/lib/api-schemas";

type BadgeTone = React.ComponentProps<typeof Badge>["tone"];

const OUTCOME_BADGES: {
  key: keyof CampaignOutcomeCounts;
  label: string;
  tone: BadgeTone;
  Icon: ComponentType<{ "aria-hidden": boolean }>;
}[] = [
  { key: "connected", label: "Connected", tone: "neutral", Icon: PhoneCall },
  { key: "noAnswer", label: "No answer", tone: "warning", Icon: PhoneMissed },
  { key: "failed", label: "Failed", tone: "danger", Icon: OctagonX },
  { key: "optedOut", label: "Opted out", tone: "neutral", Icon: Ban },
  { key: "promiseToPay", label: "Promise to pay", tone: "success", Icon: CircleCheck },
];

function ProgressBar({ attempted, total }: { attempted: number; total: number }) {
  const percent = total === 0 ? 0 : Math.min(100, Math.round((attempted / total) * 100));
  const label = `${attempted} / ${total} borrowers`;
  return (
    <div className="flex flex-col gap-1">
      <p className="font-mono text-sm">{label}</p>
      <div
        role="progressbar"
        aria-label="Borrowers called"
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={attempted}
        aria-valuetext={label}
        className="h-2 w-full max-w-md overflow-hidden rounded-full bg-surface-3"
      >
        <div className="h-full bg-primary transition-[width] motion-reduce:transition-none" style={{ width: `${percent}%` }} />
      </div>
    </div>
  );
}

export function CampaignProgress({ detail }: { detail: CampaignDetail }) {
  return (
    <div className="mb-4 flex flex-col gap-3">
      <ProgressBar attempted={detail.attempted} total={detail.total} />
      <p className="text-sm">
        Calls made: <span className="font-mono">{detail.callsMade}</span>
      </p>
      <ul aria-label="Call outcomes" className="flex flex-wrap gap-2">
        {OUTCOME_BADGES.map(({ key, label, tone, Icon }) => (
          <li key={key}>
            <Badge tone={tone}>
              <Icon aria-hidden />
              {label}
              <span className="font-mono">{detail.outcomeCounts[key]}</span>
            </Badge>
          </li>
        ))}
      </ul>
    </div>
  );
}
