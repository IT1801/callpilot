import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { aBorrower } from "./campaign-fixtures";
import { BorrowerOutcome } from "./borrower-outcome";

describe("BorrowerOutcome", () => {
  it("shows a promise with the amount in rupees and the date", () => {
    render(<BorrowerOutcome borrower={aBorrower({ promise: { amountRupees: 36900, promisedFor: "2026-12-30" } })} />);

    expect(screen.getByText("Promise to pay ₹36,900 · 30 Dec 2026")).toBeInTheDocument();
  });

  it("shows a promise over the attempt that produced it", () => {
    render(
      <BorrowerOutcome
        borrower={aBorrower({
          lastOutcome: "promise_to_pay",
          promise: { amountRupees: 5000, promisedFor: "2026-12-31" },
        })}
      />,
    );

    expect(screen.getByText("Promise to pay ₹5,000 · 31 Dec 2026")).toBeInTheDocument();
    expect(screen.getAllByText(/Promise to pay/)).toHaveLength(1);
  });

  it("shows the skip reason and when the borrower can next be called, in IST", () => {
    render(
      <BorrowerOutcome
        borrower={aBorrower({
          skipReason: "Skipped: outside calling hours",
          nextEligibleIst: "2026-12-25T02:30:00Z",
        })}
      />,
    );

    expect(screen.getByText("Skipped: outside calling hours")).toBeInTheDocument();
    expect(screen.getByText("Next: 25 Dec 2026 08:00:00 IST")).toBeInTheDocument();
  });

  it("shows only the skip reason when there is no next eligible time", () => {
    render(<BorrowerOutcome borrower={aBorrower({ skipReason: "Skipped: daily limit reached" })} />);

    expect(screen.getByText("Skipped: daily limit reached")).toBeInTheDocument();
    expect(screen.queryByText(/^Next:/)).not.toBeInTheDocument();
  });

  it("shows the skip reason beside an earlier attempt's outcome, never instead of it", () => {
    render(
      <BorrowerOutcome borrower={aBorrower({ lastOutcome: "no_answer", skipReason: "Skipped: weekly limit reached" })} />,
    );

    expect(screen.getByText("Skipped: weekly limit reached")).toBeInTheDocument();
    expect(screen.getByText("No answer")).toBeInTheDocument();
  });

  it("shows the outcome of the last attempt with its detail", () => {
    render(<BorrowerOutcome borrower={aBorrower({ lastOutcome: "no_answer", lastDetail: "not_available" })} />);

    expect(screen.getByText("No answer")).toBeInTheDocument();
    expect(screen.getByText("Not available")).toBeInTheDocument();
  });

  it("shows only the outcome when the attempt has no detail", () => {
    render(<BorrowerOutcome borrower={aBorrower({ lastOutcome: "connected", lastDetail: null })} />);

    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(screen.queryByText("Not available")).not.toBeInTheDocument();
  });

  it("shows 'Not called yet' for a borrower with no attempt, skip or promise", () => {
    render(<BorrowerOutcome borrower={aBorrower()} />);

    expect(screen.getByText("Not called yet")).toBeInTheDocument();
  });

  it("gives every outcome an icon as well as text, so colour is never the only cue", () => {
    const { container } = render(<BorrowerOutcome borrower={aBorrower({ lastOutcome: "failed" })} />);

    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });
});
