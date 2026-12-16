"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef } from "react";
import { TierBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { ApiError, apiGet } from "@/lib/api";
import type { EscalationDetail } from "@/lib/api-schemas";
import { formatDuration } from "@/lib/format";
import { useRemoteData } from "@/lib/use-remote-data";
import { LoadingRows, PanelError } from "@/features/calls/panel-states";
import { EscalationStatusBadge } from "./escalation-status-badge";
import { AgentActions, AiSummary, LastTurns, PacketSection, VerificationTimeline } from "./packet-sections";
import { liveWaitSeconds, receiveNow, type Received } from "./wait-clock";

const TAKEOVER_BLOCKED_REASON = "Caller has left the call";
const TAKEOVER_UNAVAILABLE_REASON = "Taking over isn't available yet.";

function PacketHeader({ escalation, receivedAtMs, nowMs }: { escalation: EscalationDetail; receivedAtMs: number; nowMs: number }) {
  const waitSeconds = liveWaitSeconds(escalation.waitSeconds, receivedAtMs, nowMs);
  return (
    <header className="flex flex-col gap-2">
      <h2 className="font-heading text-lg font-semibold">{escalation.customerName}</h2>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm">
        <span className="font-mono">{escalation.maskedAccount}</span>
        <TierBadge tier={escalation.tier} />
        <EscalationStatusBadge status={escalation.status} />
        <span className="font-mono">Waiting {formatDuration(waitSeconds * 1000)}</span>
      </div>
      <p className="text-base">{escalation.reasonText}</p>
    </header>
  );
}

function TakeoverFooter({ status }: { status: EscalationDetail["status"] }) {
  const reason = status === "callback_needed" ? TAKEOVER_BLOCKED_REASON : TAKEOVER_UNAVAILABLE_REASON;
  return (
    <footer className="sticky bottom-0 flex items-center gap-3 border-t border-border bg-surface p-3">
      <Button disabled aria-describedby="takeover-reason">
        Accept and take over
      </Button>
      <p id="takeover-reason" className="text-sm text-muted-foreground">
        {reason}
      </p>
    </footer>
  );
}

function PacketBody({ received, nowMs }: { received: Received<EscalationDetail>; nowMs: number }) {
  const { payload: escalation, receivedAtMs } = received;
  const summary = escalation.handoverSummary;
  return (
    <>
      <div className="mx-auto flex max-w-[720px] flex-col gap-6 p-4">
        <PacketHeader escalation={escalation} receivedAtMs={receivedAtMs} nowMs={nowMs} />
        <AiSummary summary={summary.aiSummary} />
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
      <TakeoverFooter status={escalation.status} />
    </>
  );
}

function errorMessageFor(error: Error): string {
  return error instanceof ApiError && error.status === 404
    ? "Escalation not found"
    : "Couldn't load the handover summary";
}

function useReloadOnChange(token: number, reload: () => void) {
  const tokenAtMount = useRef(token);
  useEffect(() => {
    if (token !== tokenAtMount.current) reload();
  }, [token, reload]);
}

type HandoverPacketProps = { escalationId: string; refreshToken: number; nowMs: number };

export function HandoverPacket({ escalationId, refreshToken, nowMs }: HandoverPacketProps) {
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
      {received ? <PacketBody received={received} nowMs={nowMs} /> : null}
    </div>
  );
}
