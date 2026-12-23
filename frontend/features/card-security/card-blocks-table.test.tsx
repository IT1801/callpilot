import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { CardBlockRow } from "@/lib/api-schemas";
import { CardBlocksTable } from "./card-blocks-table";
import { aCardBlockRow } from "./card-security-fixtures";

const apiGet = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));

async function renderBlocks(blocks: CardBlockRow[]) {
  apiGet.mockResolvedValue(blocks);
  render(<CardBlocksTable />);
  await screen.findAllByRole("row");
}

function dataRows(): HTMLElement[] {
  return screen.getAllByRole("row").slice(1);
}

describe("card blocks rows", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("asks the card-blocks endpoint for the rows", async () => {
    await renderBlocks([aCardBlockRow()]);

    expect(apiGet).toHaveBeenCalledWith("/card-security/blocks");
  });

  it("describes a debit card as 'Debit ending' its last four digits", async () => {
    await renderBlocks([aCardBlockRow({ cardType: "debit", lastFour: "7731" })]);

    expect(within(dataRows()[0]).getByText("Debit ending 7731")).toBeInTheDocument();
  });

  it("describes a credit card as 'Credit ending' its last four digits", async () => {
    await renderBlocks([aCardBlockRow({ cardType: "credit", lastFour: "2290" })]);

    expect(within(dataRows()[0]).getByText("Credit ending 2290")).toBeInTheDocument();
  });

  it.each([
    ["lost", "Lost"],
    ["stolen", "Stolen"],
    ["suspected_fraud", "Suspected fraud"],
  ] as const)("labels the %s reason as %s", async (reason, label) => {
    await renderBlocks([aCardBlockRow({ reason })]);

    const row = dataRows()[0];
    expect(within(row).getByText(label, { exact: true })).toBeInTheDocument();
    expect(row.textContent).not.toContain("_");
  });

  it("shows the reference in a monospace cell", async () => {
    await renderBlocks([aCardBlockRow({ reference: "REF-4F2K-9QXA" })]);

    expect(within(dataRows()[0]).getByText("REF-4F2K-9QXA")).toHaveClass("font-mono");
  });

  it("shows the block time in IST", async () => {
    await renderBlocks([aCardBlockRow({ blockedAtIst: "2026-03-02T10:15:00+05:30" })]);

    const row = dataRows()[0];
    expect(within(row).getByText("2 Mar 2026")).toBeInTheDocument();
    expect(within(row).getByText("10:15:00")).toHaveClass("font-mono");
  });

  it("converts a UTC timestamp to IST rather than printing it as sent", async () => {
    await renderBlocks([aCardBlockRow({ blockedAtIst: "2026-03-02T04:45:00Z" })]);

    expect(within(dataRows()[0]).getByText("10:15:00")).toBeInTheDocument();
  });

  it("keeps the IST calendar date for a time just before midnight", async () => {
    await renderBlocks([aCardBlockRow({ blockedAtIst: "2026-03-02T23:50:00+05:30" })]);

    const row = dataRows()[0];
    expect(within(row).getByText("2 Mar 2026")).toBeInTheDocument();
    expect(within(row).getByText("23:50:00")).toBeInTheDocument();
  });

  it("lists the rows in the order the server sent them", async () => {
    await renderBlocks([
      aCardBlockRow({ callId: "c-new", customerName: "Newest Caller" }),
      aCardBlockRow({ callId: "c-old", customerName: "Oldest Caller" }),
    ]);

    expect(dataRows().map((row) => within(row).getByRole("link").textContent)).toEqual(["Newest Caller", "Oldest Caller"]);
  });

  it("shows one row per card when a single block covers two cards", async () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    await renderBlocks([
      aCardBlockRow({ cardType: "debit", lastFour: "3052", reference: "REF-SHARED01" }),
      aCardBlockRow({ cardType: "credit", lastFour: "7716", reference: "REF-SHARED01" }),
    ]);

    expect(dataRows().map((row) => row.textContent)).toEqual([
      expect.stringContaining("Debit ending 3052"),
      expect.stringContaining("Credit ending 7716"),
    ]);
    expect(consoleError).not.toHaveBeenCalled();
    consoleError.mockRestore();
  });

  it("labels the columns", async () => {
    await renderBlocks([aCardBlockRow()]);

    expect(screen.getAllByRole("columnheader").map((header) => header.textContent)).toEqual([
      "Time (IST)",
      "Customer",
      "Card",
      "Reason",
      "Reference",
    ]);
  });
});

describe("card blocks row links", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("makes each row a single link to its own call", async () => {
    await renderBlocks([aCardBlockRow({ callId: "call-1" }), aCardBlockRow({ callId: "call-2", customerName: "Diya Kapoor" })]);

    const hrefs = dataRows().map((row) => within(row).getAllByRole("link").map((link) => link.getAttribute("href")));

    expect(hrefs).toEqual([["/calls/call-1"], ["/calls/call-2"]]);
  });

  it("stretches the link over the whole row so any part of it opens the call", async () => {
    await renderBlocks([aCardBlockRow()]);

    const row = dataRows()[0];
    expect(row).toHaveClass("relative");
    expect(within(row).getByRole("link")).toHaveClass("after:absolute", "after:inset-0");
  });

  it("reaches the rows with the Tab key, one stop per row", async () => {
    await renderBlocks([aCardBlockRow({ customerName: "First Caller" }), aCardBlockRow({ customerName: "Second Caller" })]);

    await userEvent.tab();
    expect(screen.getByRole("link", { name: "First Caller" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Second Caller" })).toHaveFocus();
  });

  it("titles the customer name so a truncated name can still be read", async () => {
    const longName = "Venkatasubramanian Raghunathan Iyer-Chandrasekharan";
    await renderBlocks([aCardBlockRow({ customerName: longName })]);

    expect(screen.getByRole("link", { name: longName })).toHaveAttribute("title", longName);
  });
});

describe("card blocks mobile layout", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("turns the table into a stack of cards below the md breakpoint", async () => {
    await renderBlocks([aCardBlockRow()]);

    expect(screen.getByRole("table")).toHaveClass("max-md:block");
    expect(screen.getAllByRole("rowgroup")[1]).toHaveClass("max-md:flex", "max-md:flex-col");
    expect(dataRows()[0]).toHaveClass("max-md:flex", "max-md:flex-wrap", "max-md:rounded-lg", "max-md:border");
  });

  it("hides the column headings visually on a phone but keeps them for screen readers", async () => {
    await renderBlocks([aCardBlockRow()]);

    expect(screen.getAllByRole("rowgroup")[0]).toHaveClass("max-md:sr-only");
  });

  it("leads each card with the customer, then the time, then the details", async () => {
    await renderBlocks([aCardBlockRow()]);

    const cells = within(dataRows()[0]).getAllByRole("cell");
    const orderOf = (cell: HTMLElement) => /max-md:order-(\d)/.exec(cell.className)?.[1];
    expect(cells.map(orderOf)).toEqual(["2", "1", "3", "3", "3"]);
    expect(within(cells[1]).getByRole("link")).toBeInTheDocument();
  });
});

describe("card blocks panel states", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("shows the empty state with its exact wording when nothing has been blocked", async () => {
    apiGet.mockResolvedValue([]);
    render(<CardBlocksTable />);

    expect(await screen.findByRole("heading", { name: "No card blocks yet" })).toBeInTheDocument();
    expect(screen.getByText("Blocked cards appear here with their reference.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("shows a loading skeleton and no table or empty state while the rows load", () => {
    apiGet.mockReturnValue(new Promise(() => {}));
    render(<CardBlocksTable />);

    expect(screen.getByRole("status", { name: "Loading" })).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(screen.queryByText("No card blocks yet")).not.toBeInTheDocument();
  });

  it("replaces the skeleton with the rows once they arrive", async () => {
    await renderBlocks([aCardBlockRow()]);

    expect(screen.queryByRole("status", { name: "Loading" })).not.toBeInTheDocument();
  });

  it("shows an error with a Retry button when the rows cannot be loaded", async () => {
    apiGet.mockRejectedValue(new Error("boom"));
    render(<CardBlocksTable />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Couldn't load card blocks");
    expect(within(alert).getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(screen.queryByText("No card blocks yet")).not.toBeInTheDocument();
  });

  it("loads the rows and clears the error when Retry succeeds", async () => {
    apiGet.mockRejectedValueOnce(new Error("boom")).mockResolvedValueOnce([aCardBlockRow({ customerName: "Aarav Mehta" })]);
    render(<CardBlocksTable />);

    await userEvent.click(await screen.findByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("link", { name: "Aarav Mehta" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("keeps the error and Retry button when Retry fails again, and still lets the next Retry succeed", async () => {
    apiGet
      .mockRejectedValueOnce(new Error("first"))
      .mockRejectedValueOnce(new Error("second"))
      .mockResolvedValueOnce([aCardBlockRow({ customerName: "Aarav Mehta" })]);
    render(<CardBlocksTable />);

    await userEvent.click(await screen.findByRole("button", { name: "Retry" }));
    await waitFor(() => expect(apiGet).toHaveBeenCalledTimes(2));

    expect(screen.getByRole("alert")).toHaveTextContent("Couldn't load card blocks");
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("link", { name: "Aarav Mehta" })).toBeInTheDocument();
    expect(apiGet).toHaveBeenCalledTimes(3);
  });
});

describe("card blocks sensitive values", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("renders none of the unexpected sensitive fields the server might send", async () => {
    const withSecrets = {
      ...aCardBlockRow(),
      cardNumber: "4111111111117731",
      fullCardNumber: "4111 1111 1111 7731",
      accountNumber: "501200004821",
      cvv: "913",
      passcode: "482913",
      dateOfBirth: "1988-04-12",
      phone: "+91 98765 43210",
    } as CardBlockRow;
    await renderBlocks([withSecrets]);

    const rendered = document.body.innerHTML;
    for (const secret of ["4111111111117731", "4111 1111 1111 7731", "501200004821", "482913", "1988-04-12", "+91 98765 43210", "913"]) {
      expect(rendered).not.toContain(secret);
    }
  });

  it("shows only the last four digits of the card", async () => {
    await renderBlocks([aCardBlockRow({ lastFour: "7731" })]);

    expect(dataRows()[0].textContent).toMatch(/ending 7731/);
    expect(dataRows()[0].textContent?.match(/\d{5,}/)).toBeNull();
  });
});
