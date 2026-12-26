import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { EscalationCard as EscalationCardData } from "@/lib/api-schemas";
import { EscalationCard } from "./escalation-card";
import { anEscalationCard } from "./escalation-fixtures";

type Props = Partial<React.ComponentProps<typeof EscalationCard>>;

function renderCard(escalation: EscalationCardData = anEscalationCard(), props: Props = {}) {
  const onSelect = vi.fn();
  render(
    <ul>
      <EscalationCard
        escalation={escalation}
        receivedAtMs={10_000}
        nowMs={10_000}
        isSelected={false}
        isNew={false}
        onSelect={onSelect}
        {...props}
      />
    </ul>,
  );
  return { onSelect, card: screen.getByRole("button") };
}

describe("escalation card", () => {
  it("shows the customer, the reason, the masked account and the wait", () => {
    const { card } = renderCard();

    expect(card).toHaveTextContent("Aarav Mehta");
    expect(card).toHaveTextContent("The caller asked to speak to a person.");
    expect(card).toHaveTextContent("XXXX 4821");
    expect(card).toHaveTextContent("Waiting 02:14");
  });

  it("never shows a full account number", () => {
    const { card } = renderCard(anEscalationCard({ maskedAccount: "XXXX 4821" }));

    expect(card).not.toHaveTextContent(/\d{8,}/);
  });

  it("labels an unverified caller T0 Unverified", () => {
    renderCard(anEscalationCard({ tier: "T0" }));

    expect(screen.getByText("T0 Unverified")).toBeInTheDocument();
  });

  it("labels a verified caller T1 Basic", () => {
    renderCard(anEscalationCard({ tier: "T1" }));

    expect(screen.getByText("T1 Basic")).toBeInTheDocument();
  });

  it("marks a caller who is still waiting as Waiting", () => {
    renderCard(anEscalationCard({ status: "waiting" }));

    const badge = screen.getByText("Waiting");
    expect(badge.querySelector("svg")).not.toBeNull();
    expect(screen.queryByText(/urgent/i)).not.toBeInTheDocument();
    expect(document.querySelector(".lucide-siren")).toBeNull();
    expect(screen.queryByText("Callback needed")).not.toBeInTheDocument();
  });

  it("marks a caller who has left as Callback needed", () => {
    renderCard(anEscalationCard({ status: "callback_needed" }));

    expect(screen.getByText("Callback needed")).toBeInTheDocument();
    expect(screen.queryByText("Waiting")).not.toBeInTheDocument();
  });

  it("counts the wait up from the moment the card was received", () => {
    renderCard(anEscalationCard({ waitSeconds: 134 }), { receivedAtMs: 10_000, nowMs: 15_000 });

    expect(screen.getByText("Waiting 02:19")).toBeInTheDocument();
  });

  it("ignores how long ago the server says the wait began when counting from receipt", () => {
    renderCard(anEscalationCard({ waitSeconds: 5, waitingSince: "1999-12-31T00:00:00Z" }));

    expect(screen.getByText("Waiting 00:05")).toBeInTheDocument();
  });

  it("shows a callback as the time the caller waited, frozen however long ago it was received", () => {
    renderCard(anEscalationCard({ status: "callback_needed", waitSeconds: 134 }), { receivedAtMs: 10_000, nowMs: 3_610_000 });

    expect(screen.getByText("Waited 02:14")).toBeInTheDocument();
    expect(screen.queryByText(/Waiting/)).not.toBeInTheDocument();
  });

  it("says Waiting, not Waited, for a caller who is still on the line", () => {
    renderCard(anEscalationCard({ status: "waiting", waitSeconds: 134 }));

    expect(screen.getByText("Waiting 02:14")).toBeInTheDocument();
    expect(screen.queryByText(/Waited/)).not.toBeInTheDocument();
  });

  it("flags a newly arrived escalation as New", () => {
    renderCard(anEscalationCard(), { isNew: true });

    expect(screen.getByText("New")).toBeInTheDocument();
  });

  it("does not flag an already seen escalation as New", () => {
    renderCard(anEscalationCard(), { isNew: false });

    expect(screen.queryByText("New")).not.toBeInTheDocument();
  });

  it("marks the selected card as current for assistive technology", () => {
    const { card } = renderCard(anEscalationCard(), { isSelected: true });

    expect(card).toHaveAttribute("aria-current", "true");
  });

  it("does not mark an unselected card as current", () => {
    const { card } = renderCard(anEscalationCard(), { isSelected: false });

    expect(card).not.toHaveAttribute("aria-current");
  });

  it("selects the escalation when clicked", async () => {
    const { card, onSelect } = renderCard();

    await userEvent.click(card);

    expect(onSelect).toHaveBeenCalledTimes(1);
  });

  it("can be selected from the keyboard", async () => {
    const { card, onSelect } = renderCard();
    card.focus();

    await userEvent.keyboard("{Enter}");

    expect(onSelect).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["dispute", "Dispute"],
    ["stop_calling", "Stop calling"],
  ] as const)("shows a %s escalation with a '%s' badge and 'Callback needed'", (reason, label) => {
    const { card } = renderCard(anEscalationCard({ reason, status: "callback_needed" }));

    expect(card).toHaveTextContent(label);
    expect(card).toHaveTextContent("Callback needed");
  });

  it("shows no dispute or stop-calling badge on an ordinary escalation", () => {
    const { card } = renderCard(anEscalationCard({ reason: "human_requested" }));

    expect(card).not.toHaveTextContent("Dispute");
    expect(card).not.toHaveTextContent("Stop calling");
  });

  it("offers no way to lift a dispute or stop-calling hold", () => {
    renderCard(anEscalationCard({ reason: "dispute", status: "callback_needed" }));

    const controls = [...screen.getAllByRole("button"), ...screen.queryAllByRole("link")];
    expect(controls.filter((control) => /lift|release|remove.*hold|clear.*hold/i.test(control.textContent ?? ""))).toEqual([]);
  });
});
