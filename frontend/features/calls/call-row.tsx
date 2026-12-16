"use client";

import Link from "next/link";
import { StatusBadge } from "@/components/status-badge";
import type { CallSummary } from "@/lib/api-schemas";
import { formatCallDuration, formatIstDate, formatIstTime } from "@/lib/format";

export function CallRow({ call, nowMs }: { call: CallSummary; nowMs: number }) {
  const duration = formatCallDuration(call.startedAt, call.endedAt, nowMs);
  return (
    <tr className="relative h-8 border-b border-border last:border-b-0 hover:bg-surface-2 max-md:block max-md:p-3">
      <td className="px-3 py-1 text-sm max-md:block max-md:p-0">
        <span className="font-medium">{formatIstDate(call.startedAt)}</span>{" "}
        <span className="font-mono text-muted-foreground">{formatIstTime(call.startedAt)}</span>
      </td>
      <td className="px-3 py-1 text-sm max-md:block max-md:p-0">
        <Link
          href={`/calls/${call.id}`}
          className="font-medium after:absolute after:inset-0 after:content-['']"
        >
          {call.customerName}
        </Link>
      </td>
      <td className="px-3 py-1 font-mono text-sm max-md:block max-md:p-0">{call.maskedAccount}</td>
      <td className="px-3 py-1 text-right font-mono text-sm max-md:block max-md:p-0 max-md:text-left">
        {duration}
      </td>
      <td className="px-3 py-1 text-sm max-md:block max-md:p-0">
        <StatusBadge status={call.status} elapsed={call.status === "LIVE" ? duration : undefined} />
      </td>
    </tr>
  );
}
