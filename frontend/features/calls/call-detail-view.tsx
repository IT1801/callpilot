"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useCallback } from "react";
import { StatusBadge, TierBadge } from "@/components/status-badge";
import { Transcript } from "@/components/transcript";
import { ApiError, apiGet } from "@/lib/api";
import type { CallDetail } from "@/lib/api-schemas";
import { formatCallDuration, formatIstDate, formatIstTime } from "@/lib/format";
import { useRemoteData } from "@/lib/use-remote-data";
import { useServerEvents } from "@/lib/use-server-events";
import { OutboundMarker } from "./outbound-marker";
import { LoadingRows, PanelError } from "./panel-states";
import { useNow } from "./use-now";

function CallHeader({ call }: { call: CallDetail }) {
  const nowMs = useNow(call.status === "LIVE");
  const duration = formatCallDuration(call.startedAt, call.endedAt, nowMs);
  return (
    <header className="mb-4 flex flex-col gap-2">
      <h1 className="font-heading text-xl font-semibold">{call.customerName}</h1>
      {call.direction === "outbound" && call.campaignName ? (
        <OutboundMarker campaignName={call.campaignName} className="text-sm" />
      ) : null}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
        <StatusBadge status={call.status} elapsed={call.status === "LIVE" ? duration : undefined} />
        <TierBadge tier={call.tier} />
        <span className="font-mono">{call.maskedAccount}</span>
        <span>
          {formatIstDate(call.startedAt)}{" "}
          <span className="font-mono">{formatIstTime(call.startedAt)}</span> IST
        </span>
        <span>
          Duration <span className="font-mono">{duration}</span>
        </span>
      </div>
    </header>
  );
}

function errorMessageFor(error: Error): string {
  return error instanceof ApiError && error.status === 404 ? "Call not found" : "Couldn't load this call";
}

export function CallDetailView({ callId }: { callId: string }) {
  const loadCall = useCallback(() => apiGet<CallDetail>(`/calls/${callId}`), [callId]);
  const { data: call, error, isLoading, reload } = useRemoteData(loadCall);
  useServerEvents(useCallback((event) => event.callId === callId && reload(), [callId, reload]));

  return (
    <section aria-label="Call detail" className="mx-auto max-w-[1100px]">
      <Link href="/calls" className="mb-3 inline-flex items-center gap-1 text-sm text-accent hover:underline">
        <ArrowLeft className="size-3.5" aria-hidden />
        All calls
      </Link>
      {isLoading ? <LoadingRows /> : null}
      {!isLoading && error && !call ? <PanelError message={errorMessageFor(error)} onRetry={reload} /> : null}
      {call ? (
        <>
          <CallHeader call={call} />
          <div className="rounded-lg border border-border bg-surface p-3">
            <h2 className="mb-3 text-md font-semibold">Transcript</h2>
            {call.turns.length === 0 ? (
              <p className="text-sm text-muted-foreground">No transcript was recorded for this call.</p>
            ) : (
              <Transcript lines={call.turns} />
            )}
          </div>
        </>
      ) : null}
    </section>
  );
}
