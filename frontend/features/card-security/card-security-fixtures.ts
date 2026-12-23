import type { CardBlockRow, FailedAttemptRow } from "@/lib/api-schemas";

export function aCardBlockRow(overrides: Partial<CardBlockRow> = {}): CardBlockRow {
  return {
    callId: "call-1",
    customerName: "Aarav Mehta",
    cardType: "debit",
    lastFour: "7731",
    reason: "lost",
    reference: "REF-4F2K-9QXA",
    blockedAtIst: "2026-03-02T10:15:00+05:30",
    ...overrides,
  };
}

export function aFailedAttemptRow(overrides: Partial<FailedAttemptRow> = {}): FailedAttemptRow {
  return {
    callId: "call-2",
    customerName: "Diya Nair",
    callType: "Card block",
    failedStep: "Passcode wrong",
    atIst: "2026-03-02T11:40:00+05:30",
    ...overrides,
  };
}
