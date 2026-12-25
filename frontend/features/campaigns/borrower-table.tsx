import { ExternalLink } from "lucide-react";
import Link from "next/link";
import type { BorrowerRow } from "@/lib/api-schemas";
import { formatRupeesFromPaise } from "@/lib/format";
import { BorrowerOutcome } from "./borrower-outcome";

const COLUMN_LABELS = ["Borrower", "Loan", "Overdue", "Attempts in the last 7 days", "Last outcome", "Call"];

function CallLink({ borrower }: { borrower: BorrowerRow }) {
  if (!borrower.lastCallId) return null;
  return (
    <Link href={`/calls/${borrower.lastCallId}`} className="inline-flex min-h-8 items-center gap-1 text-accent hover:underline">
      <ExternalLink className="size-3.5" aria-hidden />
      View call
      <span className="sr-only"> with {borrower.name}</span>
    </Link>
  );
}

export function BorrowerTable({ borrowers }: { borrowers: BorrowerRow[] }) {
  return (
    <table className="w-full">
      <thead>
        <tr className="h-8 bg-surface-2 text-left">
          {COLUMN_LABELS.map((label) => (
            <th
              key={label}
              scope="col"
              className="px-3 text-2xs font-medium tracking-[0.04em] text-muted-foreground uppercase"
            >
              {label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody className="divide-y divide-border">
        {borrowers.map((borrower) => (
          <tr key={borrower.row} className="align-top">
            <td className="px-3 py-2 text-sm font-medium">{borrower.name}</td>
            <td className="px-3 py-2 font-mono text-sm">{borrower.loanId}</td>
            <td className="px-3 py-2 font-mono text-sm">{formatRupeesFromPaise(borrower.overdueAmountPaise)}</td>
            <td className="px-3 py-2 font-mono text-sm">{borrower.attemptsLast7Days}</td>
            <td className="px-3 py-2 text-sm">
              <BorrowerOutcome borrower={borrower} />
            </td>
            <td className="px-3 py-2 text-sm">
              <CallLink borrower={borrower} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
