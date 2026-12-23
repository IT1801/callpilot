import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { EscalationCard as EscalationCardData } from "@/lib/api-schemas";
import { EscalationCard } from "./escalation-card";
import { anEscalationCard } from "./escalation-fixtures";

type Props = Partial<React.ComponentProps<typeof EscalationCard>>;

function renderCard(escalation: EscalationCardData, props: Props = {}) {
  render(
    <ul>
      <EscalationCard
        escalation={escalation}
        receivedAtMs={10_000}
        nowMs={10_000}
        isSelected={false}
        isNew={false}
        onSelect={vi.fn()}
        {...props}
      />
    </ul>,
  );
  return screen.getByRole("button");
}

const urgent = (overrides: Partial<EscalationCardData> = {}) => anEscalationCard({ isUrgent: true, ...overrides });

describe("urgent escalation card", () => {
  it("shows the URGENT badge with a siren icon", () => {
    const card = renderCard(urgent());

    expect(card).toHaveTextContent("Urgent");
    expect(card.querySelector(".lucide-siren")).not.toBeNull();
  });

  it("shows no URGENT badge or siren on a non-urgent card", () => {
    const card = renderCard(anEscalationCard({ isUrgent: false }));

    expect(card).not.toHaveTextContent(/urgent/i);
    expect(card.querySelector(".lucide-siren")).toBeNull();
  });

  it("keeps the URGENT badge on a card that needs a callback", () => {
    const card = renderCard(urgent({ status: "callback_needed" }));

    expect(card).toHaveTextContent("Urgent");
    expect(card).toHaveTextContent("Callback needed");
  });

  it("draws the rose bar on an urgent card", () => {
    expect(renderCard(urgent())).toHaveClass("border-l-urgent");
  });

  it("lets the rose bar win over the callback status bar", () => {
    const card = renderCard(urgent({ status: "callback_needed" }));

    expect(card).toHaveClass("border-l-urgent");
    expect(card).not.toHaveClass("border-l-warning");
  });

  it("keeps the status bar on a non-urgent card", () => {
    const card = renderCard(anEscalationCard({ status: "callback_needed" }));

    expect(card).toHaveClass("border-l-warning");
    expect(card).not.toHaveClass("border-l-urgent");
  });
});

describe("urgent escalation flash", () => {
  it("flashes a new urgent card", () => {
    expect(renderCard(urgent(), { isNew: true })).toHaveClass("animate-urgent-flash");
  });

  it("does not flash an urgent card that was already in the inbox", () => {
    expect(renderCard(urgent(), { isNew: false })).not.toHaveClass("animate-urgent-flash");
  });

  it("does not flash a new card that is not urgent", () => {
    expect(renderCard(anEscalationCard({ isUrgent: false }), { isNew: true })).not.toHaveClass("animate-urgent-flash");
  });

  it("does not flash the selected card", () => {
    expect(renderCard(urgent(), { isNew: true, isSelected: true })).not.toHaveClass("animate-urgent-flash");
  });

  it("falls back to a static tint under reduced motion", () => {
    const card = renderCard(urgent(), { isNew: true });

    expect(card).toHaveClass("motion-reduce:bg-urgent-flash");
  });

  it("has no static flash tint when the card does not flash", () => {
    expect(renderCard(urgent(), { isNew: false })).not.toHaveClass("motion-reduce:bg-urgent-flash");
  });
});
