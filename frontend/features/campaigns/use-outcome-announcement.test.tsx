import { renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BorrowerRow } from "@/lib/api-schemas";
import { aBorrower, aPromise } from "./campaign-fixtures";
import { useOutcomeAnnouncement } from "./use-outcome-announcement";

function renderAnnouncement(initial: BorrowerRow[] | undefined) {
  return renderHook(({ borrowers }) => useOutcomeAnnouncement(borrowers), { initialProps: { borrowers: initial } });
}

describe("useOutcomeAnnouncement", () => {
  it("announces nothing when the borrowers first load", () => {
    const { result } = renderAnnouncement([aBorrower({ lastOutcome: "no_answer" })]);

    expect(result.current).toBe("");
  });

  it("announces nothing while the borrowers have not loaded", () => {
    const { result } = renderAnnouncement(undefined);

    expect(result.current).toBe("");
  });

  it("announces nothing for the first load that follows a wait", () => {
    const { result, rerender } = renderAnnouncement(undefined);

    rerender({ borrowers: [aBorrower({ lastOutcome: "no_answer" })] });

    expect(result.current).toBe("");
  });

  it("announces the borrower's name and new outcome when it changes", () => {
    const { result, rerender } = renderAnnouncement([aBorrower({ name: "Aarav Mehta" })]);

    rerender({ borrowers: [aBorrower({ name: "Aarav Mehta", lastOutcome: "no_answer" })] });

    expect(result.current).toBe("Aarav Mehta: No answer");
  });

  it("includes the outcome's detail", () => {
    const { result, rerender } = renderAnnouncement([aBorrower({ name: "Aarav Mehta", lastOutcome: "connected" })]);

    rerender({
      borrowers: [aBorrower({ name: "Aarav Mehta", lastOutcome: "connected", lastDetail: "not_available" })],
    });

    expect(result.current).toBe("Aarav Mehta: Connected, Not available");
  });

  it("announces a promise with its amount and date", () => {
    const { result, rerender } = renderAnnouncement([aBorrower({ name: "Aarav Mehta" })]);

    rerender({
      borrowers: [aBorrower({ name: "Aarav Mehta", promise: aPromise({ amountRupees: 5000, promisedFor: "2026-12-31" }) })],
    });

    expect(result.current).toBe("Aarav Mehta: Promise to pay ₹5,000 · 31 Dec 2026");
  });

  it("ends the announcement of a partial promise with '· Partial'", () => {
    const { result, rerender } = renderAnnouncement([aBorrower({ name: "Aarav Mehta" })]);

    rerender({
      borrowers: [
        aBorrower({ name: "Aarav Mehta", promise: aPromise({ amountRupees: 5000, promisedFor: "2026-12-31", isPartial: true }) }),
      ],
    });

    expect(result.current).toBe("Aarav Mehta: Promise to pay ₹5,000 · 31 Dec 2026 · Partial");
  });

  it("does not add '· Partial' to a full promise", () => {
    const { result, rerender } = renderAnnouncement([aBorrower({ name: "Aarav Mehta" })]);

    rerender({ borrowers: [aBorrower({ name: "Aarav Mehta", promise: aPromise({ isPartial: false }) })] });

    expect(result.current).not.toContain("Partial");
  });

  it("announces a promise that turns partial", () => {
    const { result, rerender } = renderAnnouncement([aBorrower({ name: "Aarav Mehta", promise: aPromise() })]);

    rerender({ borrowers: [aBorrower({ name: "Aarav Mehta", promise: aPromise({ isPartial: true }) })] });

    expect(result.current).toBe("Aarav Mehta: Promise to pay ₹5,000 · 31 Dec 2026 · Partial");
  });

  it("announces a skip reason", () => {
    const { result, rerender } = renderAnnouncement([aBorrower({ name: "Aarav Mehta" })]);

    rerender({ borrowers: [aBorrower({ name: "Aarav Mehta", skipReason: "Skipped: daily limit reached" })] });

    expect(result.current).toBe("Aarav Mehta: Skipped: daily limit reached");
  });

  it("announces nothing when a reload brings the same outcomes", () => {
    const { result, rerender } = renderAnnouncement([aBorrower({ lastOutcome: "no_answer" })]);

    rerender({ borrowers: [aBorrower({ lastOutcome: "no_answer" })] });

    expect(result.current).toBe("");
  });

  it("keeps the last announcement when a later reload changes nothing", () => {
    const { result, rerender } = renderAnnouncement([aBorrower({ name: "Aarav Mehta" })]);
    rerender({ borrowers: [aBorrower({ name: "Aarav Mehta", lastOutcome: "no_answer" })] });

    rerender({ borrowers: [aBorrower({ name: "Aarav Mehta", lastOutcome: "no_answer" })] });

    expect(result.current).toBe("Aarav Mehta: No answer");
  });

  it("announces only the borrower whose outcome changed", () => {
    const { result, rerender } = renderAnnouncement([
      aBorrower({ row: 2, name: "Aarav Mehta", lastOutcome: "no_answer" }),
      aBorrower({ row: 3, name: "Diya Kapoor" }),
    ]);

    rerender({
      borrowers: [
        aBorrower({ row: 2, name: "Aarav Mehta", lastOutcome: "no_answer" }),
        aBorrower({ row: 3, name: "Diya Kapoor", lastOutcome: "failed" }),
      ],
    });

    expect(result.current).toBe("Diya Kapoor: Failed");
  });
});
