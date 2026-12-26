import type { BorrowerRow, CampaignDetail, CampaignSummary, PromiseSummary } from "@/lib/api-schemas";

export function aPromise(overrides: Partial<PromiseSummary> = {}): PromiseSummary {
  return { amountRupees: 5000, promisedFor: "2026-12-31", isPartial: false, ...overrides };
}

export function aBorrower(overrides: Partial<BorrowerRow> = {}): BorrowerRow {
  return {
    row: 2,
    name: "Aarav Mehta",
    loanId: "loan-cust-aarav",
    overdueAmountPaise: 3_690_000,
    lastOutcome: null,
    lastDetail: null,
    lastCallId: null,
    promise: null,
    nextEligibleIst: null,
    skipReason: null,
    attemptsLast7Days: 0,
    isBeingCalled: false,
    ...overrides,
  };
}

export function aCampaign(overrides: Partial<CampaignSummary> = {}): CampaignSummary {
  return {
    id: "camp-1",
    name: "December reminders",
    createdAtIst: "2026-12-24T06:30:00Z",
    status: "ready",
    borrowerCount: 1,
    ...overrides,
  };
}

export function aCampaignDetail(overrides: Partial<CampaignDetail> = {}): CampaignDetail {
  return {
    campaign: aCampaign(),
    attempted: 0,
    total: 1,
    callsMade: 0,
    outcomeCounts: { connected: 0, noAnswer: 0, failed: 0, optedOut: 0, promiseToPay: 0 },
    borrowers: [aBorrower()],
    ...overrides,
  };
}
