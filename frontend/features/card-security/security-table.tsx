import Link from "next/link";
import type { ReactNode } from "react";
import { formatIstDate, formatIstTime } from "@/lib/format";

const HEADER_CELL_CLASS = "px-3 text-2xs font-medium tracking-[0.04em] text-muted-foreground uppercase";

export function SecurityTable({ columnLabels, children }: { columnLabels: string[]; children: ReactNode }) {
  return (
    <table className="w-full max-md:block">
      <thead className="max-md:sr-only">
        <tr className="h-8 bg-surface-2 text-left">
          {columnLabels.map((label) => (
            <th key={label} scope="col" className={HEADER_CELL_CLASS}>
              {label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody className="max-md:flex max-md:flex-col max-md:gap-2 max-md:p-2">{children}</tbody>
    </table>
  );
}

export function SecurityRow({ children }: { children: ReactNode }) {
  return (
    <tr className="relative h-8 border-b border-border hover:bg-surface-2 has-[a:focus-visible]:outline-2 has-[a:focus-visible]:-outline-offset-2 has-[a:focus-visible]:outline-ring md:last:border-b-0 max-md:flex max-md:h-auto max-md:min-h-11 max-md:flex-wrap max-md:items-center max-md:gap-x-3 max-md:gap-y-1 max-md:rounded-lg max-md:border max-md:p-3">
      {children}
    </tr>
  );
}

export function CustomerCell({ callId, customerName }: { callId: string; customerName: string }) {
  return (
    <td className="max-w-48 truncate px-3 py-1 text-sm whitespace-nowrap max-md:order-1 max-md:w-full max-md:max-w-none max-md:p-0 max-md:text-base">
      <Link
        href={`/calls/${callId}`}
        title={customerName}
        className="font-medium after:absolute after:inset-0 after:content-[''] focus-visible:outline-none"
      >
        {customerName}
      </Link>
    </td>
  );
}

export function TextCell({ children, mono = false }: { children: ReactNode; mono?: boolean }) {
  return (
    <td className={`px-3 py-1 text-sm whitespace-nowrap max-md:order-3 max-md:p-0${mono ? " font-mono" : ""}`}>
      {children}
    </td>
  );
}

export function IstTimeCell({ isoTimestamp }: { isoTimestamp: string }) {
  return (
    <td className="px-3 py-1 text-sm whitespace-nowrap max-md:order-2 max-md:p-0">
      <span className="font-medium">{formatIstDate(isoTimestamp)}</span>{" "}
      <span className="font-mono text-muted-foreground">{formatIstTime(isoTimestamp)}</span>
    </td>
  );
}
