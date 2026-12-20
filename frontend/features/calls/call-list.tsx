"use client";

import { TriangleAlert } from "lucide-react";
import { useCallback } from "react";
import { apiGet } from "@/lib/api";
import type { CallSummary } from "@/lib/api-schemas";
import { useRemoteData } from "@/lib/use-remote-data";
import { useServerEvents } from "@/lib/use-server-events";
import { CallRow } from "./call-row";
import { EmptyCalls, LoadingRows, PanelError } from "./panel-states";
import { useNow } from "./use-now";

const loadCalls = () => apiGet<CallSummary[]>("/calls");

const COLUMN_LABELS = ["Started (IST)", "Customer", "Account", "Duration", "Status"];

function ReconnectingBanner() {
  return (
    <p role="status" className="mb-3 flex items-center gap-1.5 rounded-md border border-warning/25 bg-warning-tint px-3 py-2 text-sm text-warning">
      <TriangleAlert className="size-3.5" aria-hidden />
      Live updates paused. Reconnecting…
    </p>
  );
}

function CallTable({ calls }: { calls: CallSummary[] }) {
  const hasLiveCall = calls.some((call) => call.status === "LIVE");
  const nowMs = useNow(hasLiveCall);
  return (
    <table className="w-full max-md:block">
      <thead className="max-md:sr-only">
        <tr className="h-8 bg-surface-2 text-left">
          {COLUMN_LABELS.map((label) => (
            <th
              key={label}
              scope="col"
              className="px-3 text-2xs font-medium tracking-[0.04em] text-muted-foreground uppercase [&:nth-child(4)]:text-right"
            >
              {label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody className="max-md:flex max-md:flex-col max-md:gap-2 max-md:p-2">
        {calls.map((call) => (
          <CallRow key={call.id} call={call} nowMs={nowMs} />
        ))}
      </tbody>
    </table>
  );
}

export function CallList() {
  const { data: calls, error, isLoading, reload } = useRemoteData(loadCalls);
  const { isConnected } = useServerEvents(
    useCallback((event) => event.type === "call.updated" && reload(), [reload]),
  );

  return (
    <section aria-labelledby="calls-heading">
      <h1 id="calls-heading" className="mb-4 font-heading text-xl font-semibold">
        Calls
      </h1>
      {isConnected ? null : <ReconnectingBanner />}
      <div className="overflow-hidden rounded-lg border border-border bg-surface">
        {isLoading ? <LoadingRows /> : null}
        {!isLoading && error && !calls ? <PanelError message="Couldn't load calls" onRetry={reload} /> : null}
        {calls && calls.length === 0 ? <EmptyCalls /> : null}
        {calls && calls.length > 0 ? <CallTable calls={calls} /> : null}
      </div>
    </section>
  );
}
