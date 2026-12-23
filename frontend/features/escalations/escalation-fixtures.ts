import type { EscalationCard, EscalationDetail } from "@/lib/api-schemas";

export function anEscalationCard(overrides: Partial<EscalationCard> = {}): EscalationCard {
  return {
    id: "esc-1",
    callId: "call-1",
    customerName: "Aarav Mehta",
    maskedAccount: "XXXX 4821",
    tier: "T0",
    reason: "human_requested",
    reasonText: "The caller asked to speak to a person.",
    status: "waiting",
    waitingSince: "2020-01-01T00:00:00Z",
    waitSeconds: 134,
    waitStoppedAt: null,
    takenOverBy: null,
    takenOverById: null,
    isUrgent: false,
    cardBlockIntent: null,
    ...overrides,
  };
}

export function anEscalationDetail(overrides: Partial<EscalationDetail> = {}): EscalationDetail {
  return {
    ...anEscalationCard(),
    handoverSummary: {
      aiSummary: "The caller asked for a person after the agent could not help.",
      verificationTimeline: [
        {
          check: "Date of birth and last 4 digits of account number",
          result: "passed",
          atIst: "2026-03-02T15:30:00+05:30",
        },
      ],
      agentActions: ["Asked for verification details", "Told the caller their available balance"],
      lastTurns: [
        { speaker: "customer", text: "a person please" },
        { speaker: "ai", text: "Of course. I'll connect you to a person now." },
      ],
      suggestedNextStep: "Ask how you can help and carry on from what the agent covered.",
      cardBlock: null,
    },
    ...overrides,
  };
}
