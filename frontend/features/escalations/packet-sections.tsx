import { CircleCheck, OctagonX } from "lucide-react";
import type { ReactNode } from "react";
import { Transcript } from "@/components/transcript";
import { Badge } from "@/components/ui/badge";
import type { HandoverSummary } from "@/lib/api-schemas";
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

function CheckResultBadge({ result }: { result: string }) {
  if (result === "passed") {
    return (
      <Badge tone="success">
        <CircleCheck aria-hidden />
        Passed
      </Badge>
    );
  }
  return (
    <Badge tone="danger">
      <OctagonX aria-hidden />
      {result === "failed" ? "Failed" : result}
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
