"use client";

import Link from "next/link";
import { StatusBadge } from "@/components/status-badge";
import { OutboundMarker } from "./outbound-marker";
import type { CallSummary } from "@/lib/api-schemas";
import { formatCallDuration, formatIstDate, formatIstTime } from "@/lib/format";

export function CallRow({ call, nowMs }: { call: CallSummary; nowMs: number }) {
  const duration = formatCallDuration(call.startedAt, call.endedAt, nowMs);
  return (
    <tr className="relative h-8 border-b border-border hover:bg-surface-2 has-[a:focus-visible]:outline-2 has-[a:focus-visible]:-outline-offset-2 has-[a:focus-visible]:outline-ring md:last:border-b-0 max-md:flex max-md:h-auto max-md:min-h-11 max-md:flex-wrap max-md:items-center max-md:gap-x-3 max-md:gap-y-1 max-md:rounded-lg max-md:border max-md:p-3">
      <td className="px-3 py-1 text-sm whitespace-nowrap max-md:order-2 max-md:p-0">
        <span className="font-medium">{formatIstDate(call.startedAt)}</span>{" "}
        <span className="font-mono text-muted-foreground">{formatIstTime(call.startedAt)}</span>
      </td>
      <td className="max-w-48 truncate px-3 py-1 text-sm whitespace-nowrap max-md:order-1 max-md:w-full max-md:max-w-none max-md:p-0 max-md:text-base">
        <Link
          href={`/calls/${call.id}`}
          title={call.customerName}
          className="font-medium after:absolute after:inset-0 after:content-[''] focus-visible:outline-none"
        >
          {call.customerName}
        </Link>
        {call.direction === "outbound" && call.campaignName ? <OutboundMarker campaignName={call.campaignName} /> : null}
      </td>
      <td className="px-3 py-1 font-mono text-sm whitespace-nowrap max-md:order-3 max-md:p-0">{call.maskedAccount}</td>
      <td className="px-3 py-1 text-right font-mono text-sm whitespace-nowrap max-md:order-4 max-md:p-0 max-md:text-left">
        {duration}
      </td>
      <td className="px-3 py-1 text-sm whitespace-nowrap max-md:order-5 max-md:p-0">
        <StatusBadge status={call.status} elapsed={call.status === "LIVE" ? duration : undefined} />
      </td>
    </tr>
  );
}
