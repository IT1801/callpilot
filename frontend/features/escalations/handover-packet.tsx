"use client";

import Link from "next/link";
import { useCallback } from "react";
import { TierBadge } from "@/components/status-badge";
import { ApiError, apiGet } from "@/lib/api";
import type { EscalationDetail } from "@/lib/api-schemas";
import { formatDuration } from "@/lib/format";
import { useReloadOnChange } from "@/lib/use-reload-on-change";
import { useRemoteData } from "@/lib/use-remote-data";
import { LoadingRows, PanelError } from "@/features/calls/panel-states";
import { AcceptFooter } from "@/features/takeover/accept-footer";
import type { TakeoverController } from "@/features/takeover/use-takeover";
import { FollowUpReasonBadge } from "./follow-up-reason-badge";
import { EscalationStatusBadge } from "./escalation-status-badge";
import { AgentActions, AiSummary, CardBlockSection, LastTurns, OutboundReminderSection, PacketSection, VerificationTimeline } from "./packet-sections";
import { UrgentBadge } from "./urgent-badge";
import { receiveNow, waitReadout, type Received } from "./wait-clock";

function PacketHeader({ escalation, receivedAtMs, nowMs }: { escalation: EscalationDetail; receivedAtMs: number; nowMs: number }) {
  const wait = waitReadout(escalation, receivedAtMs, nowMs);
  return (
    <header className="flex flex-col gap-2">
      <h2 className="font-heading text-lg font-semibold">{escalation.customerName}</h2>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm">
        <span className="font-mono">{escalation.maskedAccount}</span>
        {escalation.isUrgent ? <UrgentBadge /> : null}
        <TierBadge tier={escalation.tier} />
        <FollowUpReasonBadge reason={escalation.reason} />
        <EscalationStatusBadge status={escalation.status} />
        <span className="font-mono">{wait.verb} {formatDuration(wait.seconds * 1000)}</span>
      </div>
      <p className="text-base">{escalation.reasonText}</p>
    </header>
  );
}

type PacketBodyProps = { received: Received<EscalationDetail>; nowMs: number; takeover: TakeoverController };

function PacketBody({ received, nowMs, takeover }: PacketBodyProps) {
  const { payload: escalation, receivedAtMs } = received;
  const summary = escalation.handoverSummary;
  return (
    <>
      <div className="mx-auto flex max-w-[720px] flex-col gap-6 p-4">
        <PacketHeader escalation={escalation} receivedAtMs={receivedAtMs} nowMs={nowMs} />
        <AiSummary summary={summary.aiSummary} />
        {summary.outbound ? <OutboundReminderSection outbound={summary.outbound} /> : null}
        {summary.cardBlock ? <CardBlockSection cardBlock={summary.cardBlock} /> : null}
        <PacketSection title="Verification timeline">
          <VerificationTimeline entries={summary.verificationTimeline} />
        </PacketSection>
        <PacketSection title="What the agent tried">
          <AgentActions actions={summary.agentActions} />
        </PacketSection>
        <PacketSection title="Last turns">
          <LastTurns turns={summary.lastTurns} />
          <Link href={`/calls/${escalation.callId}`} className="text-sm text-accent hover:underline">
            Open full transcript
          </Link>
        </PacketSection>
        <PacketSection title="Suggested next step">
          <p className="text-base">{summary.suggestedNextStep}</p>
        </PacketSection>
      </div>
      <AcceptFooter escalation={escalation} takeover={takeover} />
    </>
  );
}

function errorMessageFor(error: Error): string {
  return error instanceof ApiError && error.status === 404
    ? "Escalation not found"
    : "Couldn't load the handover summary";
}

type HandoverPacketProps = { escalationId: string; refreshToken: number; nowMs: number; takeover: TakeoverController };

export function HandoverPacket({ escalationId, refreshToken, nowMs, takeover }: HandoverPacketProps) {
  const loadDetail = useCallback(
    () => receiveNow(apiGet<EscalationDetail>(`/escalations/${escalationId}`)),
    [escalationId],
  );
  const { data: received, error, isLoading, reload } = useRemoteData(loadDetail);
  useReloadOnChange(refreshToken, reload);

  return (
    <div aria-label="Handover summary" role="region" className="flex min-h-full flex-col">
      {isLoading ? <LoadingRows /> : null}
      {!isLoading && error && !received ? <PanelError message={errorMessageFor(error)} onRetry={reload} /> : null}
      {received ? <PacketBody received={received} nowMs={nowMs} takeover={takeover} /> : null}
    </div>
  );
}
