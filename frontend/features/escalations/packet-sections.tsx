import { CircleCheck, CreditCard, OctagonX, Send, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { Transcript } from "@/components/transcript";
import { Badge } from "@/components/ui/badge";
import type { CardBlockIntent, CardBlockSummary, HandoverSummary, OutboundHandover } from "@/lib/api-schemas";
import { formatIstTime } from "@/lib/format";

export function PacketSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-md font-semibold">{title}</h3>
      {children}
    </section>
  );
}

export function AiSummary({ summary }: { summary: string }) {
  return (
    <div className="rounded-lg bg-surface-2 p-3">
      <p className="mb-1 text-xs font-medium text-muted-foreground">Written by CallPilot AI</p>
      <p className="text-base">{summary}</p>
    </div>
  );
}

const NOT_VERIFIED_WARNING = "Not verified: don't discuss the loan";

export function OutboundReminderSection({ outbound }: { outbound: OutboundHandover }) {
  const warning = outbound.notVerifiedWarning || (outbound.isVerifiedForLoan ? null : NOT_VERIFIED_WARNING);
  return (
    <PacketSection title="Outbound reminder">
      {warning ? (
        <p className="flex items-center gap-2 rounded-md border border-warning/25 bg-warning-tint px-3 py-2 text-base font-semibold text-warning">
          <TriangleAlert className="size-4 shrink-0" aria-hidden />
          {warning}
        </p>
      ) : null}
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-base">
        <dt className="text-muted-foreground">Campaign</dt>
        <dd>{outbound.campaignName}</dd>
        <dt className="text-muted-foreground">Overdue</dt>
        <dd className="font-mono">{outbound.overdueAmountLabel}</dd>
        <dt className="text-muted-foreground">Promise</dt>
        <dd>{outbound.promiseStatusLabel}</dd>
      </dl>
    </PacketSection>
  );
}

const CARD_BLOCK_INTENT_LABELS: Record<CardBlockIntent, string> = {
  lost: "Lost",
  stolen: "Stolen",
  suspected_fraud: "Suspected fraud",
};

export function CardBlockSection({ cardBlock }: { cardBlock: CardBlockSummary }) {
  const isBlocked = cardBlock.statusLabel === "Card blocked";
  return (
    <PacketSection title="Card block">
      <div className="flex flex-wrap items-center gap-2 text-base">
        <span>{CARD_BLOCK_INTENT_LABELS[cardBlock.intent]}</span>
        <Badge tone={isBlocked ? "success" : "danger"}>
          {isBlocked ? <CircleCheck aria-hidden /> : <CreditCard aria-hidden />}
          {cardBlock.statusLabel}
        </Badge>
      </div>
    </PacketSection>
  );
}

const CHECK_RESULT_LABELS: Record<string, string> = {
  sent: "Sent",
  passed: "Passed",
  wrong: "Wrong code",
  expired: "Expired",
  failed: "Failed",
};

function CheckResultBadge({ result }: { result: string }) {
  const label = CHECK_RESULT_LABELS[result] ?? result;
  if (result === "passed") {
    return (
      <Badge tone="success">
        <CircleCheck aria-hidden />
        {label}
      </Badge>
    );
  }
  if (result === "sent") {
    return (
      <Badge tone="neutral">
        <Send aria-hidden />
        {label}
      </Badge>
    );
  }
  return (
    <Badge tone="danger">
      <OctagonX aria-hidden />
      {label}
    </Badge>
  );
}

export function VerificationTimeline({ entries }: { entries: HandoverSummary["verificationTimeline"] }) {
  if (entries.length === 0) {
    return <p className="text-sm text-muted-foreground">No verification checks were made on this call.</p>;
  }
  return (
    <ol className="flex flex-col gap-2 border-l border-border-strong pl-3">
      {entries.map((entry, index) => (
        <li key={index} className="flex flex-wrap items-center gap-2 text-base">
          <span>{entry.check}</span>
          <CheckResultBadge result={entry.result} />
          <span className="font-mono text-xs text-muted-foreground">{formatIstTime(entry.atIst)} IST</span>
        </li>
      ))}
    </ol>
  );
}

export function AgentActions({ actions }: { actions: string[] }) {
  if (actions.length === 0) {
    return <p className="text-sm text-muted-foreground">The agent didn&apos;t take any actions before handing over.</p>;
  }
  return (
    <ul className="list-disc pl-5 text-base">
      {actions.map((action, index) => (
        <li key={index}>{action}</li>
      ))}
    </ul>
  );
}

export function LastTurns({ turns }: { turns: HandoverSummary["lastTurns"] }) {
  if (turns.length === 0) {
    return <p className="text-sm text-muted-foreground">The caller hasn&apos;t said anything yet.</p>;
  }
  return <Transcript lines={turns} />;
}
