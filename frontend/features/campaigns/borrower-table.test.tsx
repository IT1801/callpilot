import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { BorrowerRow } from "@/lib/api-schemas";
import { aBorrower } from "./campaign-fixtures";
import { BorrowerTable } from "./borrower-table";

const rowOf = (name: string) => screen.getByText(name).closest("tr") as HTMLElement;

describe("BorrowerTable", () => {
  it("has a column for attempts in the last 7 days", () => {
    render(<BorrowerTable borrowers={[aBorrower()]} />);

    expect(screen.getByRole("columnheader", { name: "Attempts in the last 7 days" })).toBeInTheDocument();
  });

  it("shows each borrower's own attempt count in their row", () => {
    render(
      <BorrowerTable
        borrowers={[
          aBorrower({ row: 2, name: "Aarav Mehta", attemptsLast7Days: 3 }),
          aBorrower({ row: 3, name: "Diya Kapoor", attemptsLast7Days: 0 }),
        ]}
      />,
    );

    expect(within(rowOf("Aarav Mehta")).getByRole("cell", { name: "3" })).toBeInTheDocument();
    expect(within(rowOf("Diya Kapoor")).getByRole("cell", { name: "0" })).toBeInTheDocument();
  });

  it("shows the skip reason and the next eligible time, in IST, in a skipped borrower's row", () => {
    render(
      <BorrowerTable
        borrowers={[
          aBorrower({
            name: "Aarav Mehta",
            attemptsLast7Days: 1,
            lastOutcome: "no_answer",
            skipReason: "Skipped: daily limit reached",
            nextEligibleIst: "2026-12-25T02:30:00Z",
          }),
        ]}
      />,
    );

    const row = within(rowOf("Aarav Mehta"));
    expect(row.getByText("Skipped: daily limit reached")).toBeInTheDocument();
    expect(row.getByText("Next: 25 Dec 2026 08:00:00 IST")).toBeInTheDocument();
  });

  it("shows no skip text for a borrower who was not skipped", () => {
    render(<BorrowerTable borrowers={[aBorrower({ name: "Aarav Mehta", lastOutcome: "no_answer" })]} />);

    expect(screen.queryByText(/Skipped/)).not.toBeInTheDocument();
    expect(screen.queryByText(/^Next:/)).not.toBeInTheDocument();
  });

  it("has a Loan column showing each borrower's loan id", () => {
    render(<BorrowerTable borrowers={[aBorrower({ name: "Aarav Mehta", loanId: "loan-cust-aarav" })]} />);

    expect(screen.getByRole("columnheader", { name: "Loan" })).toBeInTheDocument();
    expect(within(rowOf("Aarav Mehta")).getByRole("cell", { name: "loan-cust-aarav" })).toBeInTheDocument();
  });

  it("links an attempted borrower to their call's detail", () => {
    render(<BorrowerTable borrowers={[aBorrower({ name: "Aarav Mehta", lastCallId: "call-42", lastOutcome: "connected" })]} />);

    const link = within(rowOf("Aarav Mehta")).getByRole("link", { name: /View call/ });
    expect(link).toHaveAttribute("href", "/calls/call-42");
    expect(link).toHaveAccessibleName(/^View call\s*with Aarav Mehta$/);
  });

  it("offers no call link to a borrower with no call", () => {
    render(<BorrowerTable borrowers={[aBorrower({ name: "Aarav Mehta", lastCallId: null })]} />);

    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("shows the last outcome and the skip reason together, never one instead of the other", () => {
    render(
      <BorrowerTable
        borrowers={[
          aBorrower({
            name: "Aarav Mehta",
            lastOutcome: "no_answer",
            skipReason: "Skipped: daily limit reached",
            nextEligibleIst: "2026-12-25T02:30:00Z",
          }),
        ]}
      />,
    );

    const row = within(rowOf("Aarav Mehta"));
    expect(row.getByText("No answer")).toBeInTheDocument();
    expect(row.getByText("Skipped: daily limit reached")).toBeInTheDocument();
    expect(row.getByText("Next: 25 Dec 2026 08:00:00 IST")).toBeInTheDocument();
  });

  it("shows no outcome, skip reason or next time when the borrower has neither, only that they are not called yet", () => {
    render(<BorrowerTable borrowers={[aBorrower({ name: "Aarav Mehta", lastOutcome: null, skipReason: null })]} />);

    const outcomeCell = within(rowOf("Aarav Mehta")).getAllByRole("cell")[4];
    expect(outcomeCell).toHaveTextContent(/^Not called yet$/);
  });

  it("never shows a date of birth or an account number, even when the row carries them", () => {
    const sensitiveRow = {
      ...aBorrower({ name: "Aarav Mehta" }),
      dateOfBirth: "1988-04-12",
      dob: "12 April 1988",
      accountNumber: "501200004821",
      lastFour: "4821",
      passcode: "493817",
    } as BorrowerRow;

    const { container } = render(<BorrowerTable borrowers={[sensitiveRow]} />);

    for (const secret of ["1988", "12 April", "501200004821", "4821", "493817"]) {
      expect(container).not.toHaveTextContent(secret);
    }
  });

  it("shows 'Calling…' in the row of the borrower being called, and 'Not called yet' in the others", () => {
    render(
      <BorrowerTable
        borrowers={[
          aBorrower({ row: 2, name: "Aarav Mehta", isBeingCalled: true }),
          aBorrower({ row: 3, name: "Diya Kapoor" }),
        ]}
      />,
    );

    expect(within(rowOf("Aarav Mehta")).getByText("Calling…")).toBeInTheDocument();
    expect(within(rowOf("Diya Kapoor")).getByText("Not called yet")).toBeInTheDocument();
    expect(within(rowOf("Diya Kapoor")).queryByText("Calling…")).not.toBeInTheDocument();
  });

  it("keeps the earlier outcome in the row of a borrower who is being called again", () => {
    render(
      <BorrowerTable borrowers={[aBorrower({ name: "Aarav Mehta", isBeingCalled: true, lastOutcome: "no_answer" })]} />,
    );

    const row = within(rowOf("Aarav Mehta"));
    expect(row.getByText("No answer")).toBeInTheDocument();
    expect(row.queryByText("Calling…")).not.toBeInTheDocument();
  });

  it.each([
    ["not_available", "Not available"],
    ["wrong_number", "Wrong number"],
    ["consent_refused", "Consent refused"],
    ["verification_failed", "Verification failed"],
    ["handed_to_person", "Handed to a person"],
  ])("shows the outcome detail %s as '%s' beside the Connected outcome", (detail, label) => {
    render(<BorrowerTable borrowers={[aBorrower({ name: "Aarav Mehta", lastOutcome: "connected", lastDetail: detail })]} />);

    const row = within(rowOf("Aarav Mehta"));
    expect(row.getByText("Connected")).toBeInTheDocument();
    expect(row.getByText(label)).toBeInTheDocument();
  });

  it("shows an opted-out borrower's outcome as 'Opted out'", () => {
    render(<BorrowerTable borrowers={[aBorrower({ name: "Sana Qureshi", lastOutcome: "opted_out" })]} />);

    expect(within(rowOf("Sana Qureshi")).getByText("Opted out")).toBeInTheDocument();
  });

  it.each(["Skipped: on hold (dispute)", "Skipped: on hold (stop calling)"])(
    "shows the hold skip reason '%s' in the borrower's row",
    (skipReason) => {
      render(<BorrowerTable borrowers={[aBorrower({ name: "Sana Qureshi", skipReason })]} />);

      expect(within(rowOf("Sana Qureshi")).getByText(skipReason)).toBeInTheDocument();
    },
  );

  it("offers no control to lift a hold, even on a held borrower", () => {
    render(
      <BorrowerTable
        borrowers={[aBorrower({ name: "Sana Qureshi", lastOutcome: "opted_out", skipReason: "Skipped: on hold (dispute)" })]}
      />,
    );

    expect(screen.queryAllByRole("button")).toEqual([]);
    expect(screen.queryByRole("link", { name: /lift|release|remove|hold/i })).not.toBeInTheDocument();
  });
});
