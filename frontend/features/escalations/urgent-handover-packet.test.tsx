import { render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { EscalationDetail } from "@/lib/api-schemas";
import { aTakeoverController } from "@/features/takeover/takeover-fixtures";
import { anEscalationDetail } from "./escalation-fixtures";
import { HandoverPacket } from "./handover-packet";

const apiGet = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));

async function renderPacket(detail: EscalationDetail) {
  apiGet.mockResolvedValue(detail);
  render(<HandoverPacket escalationId={detail.id} refreshToken={0} nowMs={Date.now()} takeover={aTakeoverController()} />);
  await screen.findByRole("heading", { name: detail.customerName });
  return screen.getByRole("region", { name: "Handover summary" });
}

const withCardBlock = (overrides: Partial<EscalationDetail> = {}) => {
  const base = anEscalationDetail();
  return anEscalationDetail({
    isUrgent: true,
    cardBlockIntent: "stolen",
    handoverSummary: {
      ...base.handoverSummary,
      cardBlock: { intent: "stolen", statusLabel: "Card not blocked" },
      verificationTimeline: [
        { check: "One-time passcode", result: "sent", atIst: "2026-03-02T15:30:00+05:30" },
        { check: "One-time passcode", result: "wrong", atIst: "2026-03-02T15:30:40+05:30" },
      ],
    },
    ...overrides,
  });
};

describe("urgent handover packet", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows the URGENT badge with a siren in the header", async () => {
    const packet = await renderPacket(withCardBlock());

    expect(within(packet).getByText("Urgent")).toBeInTheDocument();
    expect(packet.querySelector(".lucide-siren")).not.toBeNull();
  });

  it("shows no URGENT badge for a non-urgent escalation", async () => {
    const packet = await renderPacket(anEscalationDetail({ isUrgent: false }));

    expect(packet).not.toHaveTextContent(/urgent/i);
    expect(packet.querySelector(".lucide-siren")).toBeNull();
  });

  it("keeps the URGENT badge when a callback is needed", async () => {
    const packet = await renderPacket(withCardBlock({ status: "callback_needed" }));

    expect(within(packet).getByText("Urgent")).toBeInTheDocument();
    expect(within(packet).getAllByText("Callback needed").length).toBeGreaterThan(0);
  });

  it("shows the card-block intent and Card not blocked", async () => {
    const packet = await renderPacket(withCardBlock());

    const section = within(packet).getByRole("heading", { name: "Card block" }).closest("section")!;
    expect(section).toHaveTextContent("Stolen");
    expect(section).toHaveTextContent("Card not blocked");
  });

  it("shows the passcode entries in the verification timeline", async () => {
    const packet = await renderPacket(withCardBlock());

    const section = within(packet).getByRole("heading", { name: "Verification timeline" }).closest("section")!;
    const items = within(section).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("One-time passcode");
    expect(items[0]).toHaveTextContent("Sent");
    expect(items[1]).toHaveTextContent("Wrong code");
  });

  it("has no Card block section when the call was not a card-block call", async () => {
    const packet = await renderPacket(anEscalationDetail());

    expect(within(packet).queryByRole("heading", { name: "Card block" })).not.toBeInTheDocument();
  });

  describe("a suspected-fraud escalation after the card was blocked", () => {
    const fraudAfterBlock = () => {
      const base = anEscalationDetail();
      return anEscalationDetail({
        isUrgent: true,
        cardBlockIntent: "suspected_fraud",
        handoverSummary: {
          ...base.handoverSummary,
          cardBlock: { intent: "suspected_fraud", statusLabel: "Card blocked" },
        },
      });
    };

    it("is still marked urgent even though the card is blocked", async () => {
      const packet = await renderPacket(fraudAfterBlock());

      expect(within(packet).getByText("Urgent")).toBeInTheDocument();
      expect(packet.querySelector(".lucide-siren")).not.toBeNull();
    });

    it("shows Suspected fraud with a Card blocked success badge", async () => {
      const packet = await renderPacket(fraudAfterBlock());

      const section = within(packet).getByRole("heading", { name: "Card block" }).closest("section")!;
      expect(section).toHaveTextContent("Suspected fraud");
      expect(within(section).getByText("Card blocked")).toHaveClass("text-success");
      expect(section).not.toHaveTextContent("Card not blocked");
    });
  });
});
