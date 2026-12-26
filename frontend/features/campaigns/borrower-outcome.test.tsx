import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { aBorrower, aPromise } from "./campaign-fixtures";
import { BorrowerOutcome } from "./borrower-outcome";

describe("BorrowerOutcome", () => {
  it("shows a promise with the amount in rupees and the date", () => {
    render(<BorrowerOutcome borrower={aBorrower({ promise: aPromise({ amountRupees: 36900, promisedFor: "2026-12-30" }) })} />);

    expect(screen.getByText("Promise to pay ₹36,900 · 30 Dec 2026")).toBeInTheDocument();
  });

  it("marks a partial promise with a Partial badge that has an icon as well as text", () => {
    render(<BorrowerOutcome borrower={aBorrower({ promise: aPromise({ amountRupees: 5000, isPartial: true }) })} />);

    const partial = screen.getByText("Partial");
    expect(partial.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByText("Promise to pay ₹5,000 · 31 Dec 2026")).toBeInTheDocument();
  });

  it("shows no Partial badge for a promise of the full amount", () => {
    render(<BorrowerOutcome borrower={aBorrower({ promise: aPromise({ isPartial: false }) })} />);

    expect(screen.queryByText("Partial")).not.toBeInTheDocument();
  });

  it("shows no Partial badge when there is no promise", () => {
    render(<BorrowerOutcome borrower={aBorrower({ lastOutcome: "no_answer" })} />);

    expect(screen.queryByText("Partial")).not.toBeInTheDocument();
  });

  it("shows a promise over the attempt that produced it", () => {
    render(
      <BorrowerOutcome
        borrower={aBorrower({
          lastOutcome: "promise_to_pay",
          promise: aPromise({ amountRupees: 5000, promisedFor: "2026-12-31" }),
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

  describe("while the borrower is being called", () => {
    it("shows 'Calling…' instead of 'Not called yet' for a borrower with no earlier outcome", () => {
      render(<BorrowerOutcome borrower={aBorrower({ isBeingCalled: true })} />);

      expect(screen.getByText("Calling…")).toBeInTheDocument();
      expect(screen.queryByText("Not called yet")).not.toBeInTheDocument();
    });

    it("shows 'Not called yet' when the borrower is not being called", () => {
      render(<BorrowerOutcome borrower={aBorrower({ isBeingCalled: false })} />);

      expect(screen.getByText("Not called yet")).toBeInTheDocument();
      expect(screen.queryByText("Calling…")).not.toBeInTheDocument();
    });

    it("gives 'Calling…' an icon as well as text", () => {
      render(<BorrowerOutcome borrower={aBorrower({ isBeingCalled: true })} />);

      expect(screen.getByText("Calling…").querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    });

    it("keeps an earlier outcome, and its detail, while the borrower is called again", () => {
      render(
        <BorrowerOutcome
          borrower={aBorrower({ isBeingCalled: true, lastOutcome: "connected", lastDetail: "not_available" })}
        />,
      );

      expect(screen.getByText("Connected")).toBeInTheDocument();
      expect(screen.getByText("Not available")).toBeInTheDocument();
      expect(screen.queryByText("Calling…")).not.toBeInTheDocument();
    });

    it("keeps an earlier promise while the borrower is called again", () => {
      render(
        <BorrowerOutcome
          borrower={aBorrower({ isBeingCalled: true, promise: aPromise({ amountRupees: 5000, promisedFor: "2026-12-31" }) })}
        />,
      );

      expect(screen.getByText("Promise to pay ₹5,000 · 31 Dec 2026")).toBeInTheDocument();
      expect(screen.queryByText("Calling…")).not.toBeInTheDocument();
    });
  });
});
