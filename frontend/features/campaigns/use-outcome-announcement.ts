"use client";

import { useState } from "react";
import type { BorrowerRow } from "@/lib/api-schemas";
import { formatIstDate, formatRupees } from "@/lib/format";
import { detailLabel, outcomeLabel } from "./outcome-labels";

function describeOutcome(borrower: BorrowerRow): string | null {
  if (borrower.promise) {
    const partial = borrower.promise.isPartial ? " · Partial" : "";
    return `Promise to pay ${formatRupees(borrower.promise.amountRupees)} · ${formatIstDate(borrower.promise.promisedFor)}${partial}`;
  }
  if (borrower.skipReason) return borrower.skipReason;
  if (!borrower.lastOutcome) return null;
  const detail = borrower.lastDetail ? `, ${detailLabel(borrower.lastDetail)}` : "";
  return `${outcomeLabel(borrower.lastOutcome)}${detail}`;
}

function announcementFor(previous: BorrowerRow[], current: BorrowerRow[]): string | null {
  const before = new Map(previous.map((borrower) => [borrower.row, describeOutcome(borrower)]));
  const changed = current.find((borrower) => before.has(borrower.row) && before.get(borrower.row) !== describeOutcome(borrower));
  return changed ? `${changed.name}: ${describeOutcome(changed)}` : null;
}

export function useOutcomeAnnouncement(borrowers: BorrowerRow[] | undefined): string {
  const [seen, setSeen] = useState<BorrowerRow[] | undefined>(borrowers);
  const [announcement, setAnnouncement] = useState("");
  if (borrowers !== seen) {
    setSeen(borrowers);
    if (seen && borrowers) setAnnouncement(announcementFor(seen, borrowers) ?? announcement);
  }
  return announcement;
}
