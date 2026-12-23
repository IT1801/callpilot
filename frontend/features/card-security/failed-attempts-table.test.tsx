import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { FailedAttemptRow } from "@/lib/api-schemas";
import { aFailedAttemptRow } from "./card-security-fixtures";
import { FailedAttemptsTable } from "./failed-attempts-table";

const apiGet = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));

async function renderAttempts(attempts: FailedAttemptRow[]) {
  apiGet.mockResolvedValue(attempts);
  render(<FailedAttemptsTable />);
  await screen.findAllByRole("row");
}

function dataRows(): HTMLElement[] {
  return screen.getAllByRole("row").slice(1);
}

describe("failed attempts rows", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("asks the failed-verifications endpoint for the rows", async () => {
    await renderAttempts([aFailedAttemptRow()]);

    expect(apiGet).toHaveBeenCalledWith("/card-security/failed-verifications");
  });

  it("shows the customer, the call type, the failed step and the time in IST", async () => {
    await renderAttempts([
      aFailedAttemptRow({
        customerName: "Diya Kapoor",
        callType: "Account query",
        failedStep: "Passcode expired",
        atIst: "2026-03-02T11:40:00+05:30",
      }),
    ]);

    const row = dataRows()[0];
    expect(within(row).getByRole("link", { name: "Diya Kapoor" })).toBeInTheDocument();
    expect(within(row).getByText("Account query")).toBeInTheDocument();
    expect(within(row).getByText("Passcode expired")).toBeInTheDocument();
    expect(within(row).getByText("2 Mar 2026")).toBeInTheDocument();
    expect(within(row).getByText("11:40:00")).toHaveClass("font-mono");
  });

  it.each(["Date of birth and digits", "Passcode wrong", "Passcode expired"] as const)("shows the %s failed step", async (failedStep) => {
    await renderAttempts([aFailedAttemptRow({ failedStep })]);

    expect(within(dataRows()[0]).getByText(failedStep)).toBeInTheDocument();
  });

  it.each(["Card block", "Account query"] as const)("shows the %s call type", async (callType) => {
    await renderAttempts([aFailedAttemptRow({ callType })]);

    expect(within(dataRows()[0]).getByText(callType)).toBeInTheDocument();
  });

  it("converts a UTC timestamp to IST", async () => {
    await renderAttempts([aFailedAttemptRow({ atIst: "2026-03-02T06:10:00Z" })]);

    expect(within(dataRows()[0]).getByText("11:40:00")).toBeInTheDocument();
  });

  it("shows two failures on the same call as two rows", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    const sameMoment = { callId: "call-9", atIst: "2026-03-02T11:40:00+05:30" };
    await renderAttempts([
      aFailedAttemptRow({ ...sameMoment, failedStep: "Passcode wrong" }),
      aFailedAttemptRow({ ...sameMoment, failedStep: "Passcode wrong" }),
    ]);

    expect(dataRows()).toHaveLength(2);
    expect(consoleError).not.toHaveBeenCalled();
    consoleError.mockRestore();
  });

  it("labels the columns", async () => {
    await renderAttempts([aFailedAttemptRow()]);

    expect(screen.getAllByRole("columnheader").map((header) => header.textContent)).toEqual([
      "Time (IST)",
      "Customer",
      "Call type",
      "Failed step",
    ]);
  });

  it("has no reference column, because a failed attempt blocks nothing", async () => {
    await renderAttempts([aFailedAttemptRow()]);

    expect(screen.queryByRole("columnheader", { name: "Reference" })).not.toBeInTheDocument();
  });
});

describe("failed attempts row links", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("makes each row a single link to its own call", async () => {
    await renderAttempts([aFailedAttemptRow({ callId: "call-7" }), aFailedAttemptRow({ callId: "call-8", customerName: "Karan Malhotra" })]);

    const hrefs = dataRows().map((row) => within(row).getAllByRole("link").map((link) => link.getAttribute("href")));

    expect(hrefs).toEqual([["/calls/call-7"], ["/calls/call-8"]]);
  });

  it("stretches the link over the whole row", async () => {
    await renderAttempts([aFailedAttemptRow()]);

    expect(dataRows()[0]).toHaveClass("relative");
    expect(within(dataRows()[0]).getByRole("link")).toHaveClass("after:absolute", "after:inset-0");
  });

  it("reaches each row with the Tab key", async () => {
    await renderAttempts([aFailedAttemptRow({ customerName: "First Caller" }), aFailedAttemptRow({ customerName: "Second Caller" })]);

    await userEvent.tab();
    expect(screen.getByRole("link", { name: "First Caller" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Second Caller" })).toHaveFocus();
  });
});

describe("failed attempts mobile layout", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("stacks each row as a card below the md breakpoint with the customer first", async () => {
    await renderAttempts([aFailedAttemptRow()]);

    expect(screen.getByRole("table")).toHaveClass("max-md:block");
    expect(dataRows()[0]).toHaveClass("max-md:flex", "max-md:rounded-lg", "max-md:border");
    const orders = within(dataRows()[0])
      .getAllByRole("cell")
      .map((cell) => /max-md:order-(\d)/.exec(cell.className)?.[1]);
    expect(orders).toEqual(["2", "1", "3", "3"]);
  });
});

describe("failed attempts panel states", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("shows the empty state with its exact wording when nobody has failed", async () => {
    apiGet.mockResolvedValue([]);
    render(<FailedAttemptsTable />);

    expect(await screen.findByRole("heading", { name: "No failed verification attempts" })).toBeInTheDocument();
    expect(screen.getByText("Callers who fail a verification step appear here.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("shows a loading skeleton while the rows load", () => {
    apiGet.mockReturnValue(new Promise(() => {}));
    render(<FailedAttemptsTable />);

    expect(screen.getByRole("status", { name: "Loading" })).toBeInTheDocument();
    expect(screen.queryByText("No failed verification attempts")).not.toBeInTheDocument();
  });

  it("shows an error with Retry, and Retry loads the rows", async () => {
    apiGet.mockRejectedValueOnce(new Error("boom")).mockResolvedValueOnce([aFailedAttemptRow({ customerName: "Diya Nair" })]);
    render(<FailedAttemptsTable />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load failed verification attempts");

    await userEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("link", { name: "Diya Nair" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("keeps the error when Retry fails again, and the next Retry can still succeed", async () => {
    apiGet
      .mockRejectedValueOnce(new Error("first"))
      .mockRejectedValueOnce(new Error("second"))
      .mockResolvedValueOnce([aFailedAttemptRow({ customerName: "Diya Nair" })]);
    render(<FailedAttemptsTable />);

    await userEvent.click(await screen.findByRole("button", { name: "Retry" }));
    await waitFor(() => expect(apiGet).toHaveBeenCalledTimes(2));

    expect(screen.getByRole("alert")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("link", { name: "Diya Nair" })).toBeInTheDocument();
  });
});

describe("failed attempts sensitive values", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("renders none of the unexpected sensitive fields the server might send", async () => {
    const withSecrets = {
      ...aFailedAttemptRow(),
      enteredPasscode: "482913",
      enteredDateOfBirth: "1988-04-13",
      enteredLastFour: "4821",
      accountNumber: "501200004821",
      fullCardNumber: "4111111111117731",
      phone: "+91 98765 43210",
    } as FailedAttemptRow;
    await renderAttempts([withSecrets]);

    const rendered = document.body.innerHTML;
    for (const secret of ["482913", "1988-04-13", "501200004821", "4111111111117731", "+91 98765 43210"]) {
      expect(rendered).not.toContain(secret);
    }
  });
});
