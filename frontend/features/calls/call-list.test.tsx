import { render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CallSummary } from "@/lib/api-schemas";
import { CallList } from "./call-list";

const apiGet = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));
vi.mock("@/lib/use-server-events", () => ({ useServerEvents: () => ({ isConnected: true }) }));

function aCall(overrides: Partial<CallSummary> = {}): CallSummary {
  return {
    id: "call-1",
    customerName: "Aarav Mehta",
    maskedAccount: "XXXX 4821",
    startedAt: "2026-03-02T10:00:00Z",
    endedAt: "2026-03-02T10:02:14Z",
    status: "Completed",
    tier: "T1",
    consent: "agreed",
    ...overrides,
  };
}

async function renderCalls(calls: CallSummary[]) {
  apiGet.mockResolvedValue(calls);
  render(<CallList />);
  await screen.findByText(calls[0].customerName);
}

function dataRows(): HTMLElement[] {
  return screen.getAllByRole("row").slice(1);
}

describe("call list rows", () => {
  beforeEach(() => apiGet.mockReset());
  afterEach(() => vi.useRealTimers());

  it("makes each call a single link to its own page", async () => {
    await renderCalls([aCall({ id: "call-1" }), aCall({ id: "call-2", customerName: "Diya Kapoor" })]);

    const links = dataRows().map((row) => within(row).getAllByRole("link"));

    expect(links.map((rowLinks) => rowLinks.length)).toEqual([1, 1]);
    expect(links.map(([link]) => link.getAttribute("href"))).toEqual(["/calls/call-1", "/calls/call-2"]);
  });

  it("shows the customer, the start in IST, the masked account, the duration and the status", async () => {
    await renderCalls([aCall()]);

    const [row] = dataRows();
    expect(within(row).getByRole("link", { name: "Aarav Mehta" })).toBeInTheDocument();
    expect(row).toHaveTextContent("15:30:00");
    expect(row).toHaveTextContent("XXXX 4821");
    expect(row).toHaveTextContent("02:14");
    expect(row).toHaveTextContent("Completed");
  });

  it("shows a live call as LIVE with its running time", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-03-02T10:01:15Z"));

    await renderCalls([aCall({ status: "LIVE", endedAt: null })]);

    const [row] = dataRows();
    expect(within(row).getByText("LIVE")).toBeInTheDocument();
    expect(row).toHaveTextContent("01:15");
  });

  it("gives a long customer name a title so the truncated name can still be read", async () => {
    const longName = "Venkatasubramanian Raghunathan Iyer-Chandrasekharan";

    await renderCalls([aCall({ customerName: longName })]);

    expect(screen.getByRole("link", { name: longName })).toHaveAttribute("title", longName);
  });

  it("never shows a full account number", async () => {
    await renderCalls([aCall({ maskedAccount: "XXXX 4821" })]);

    expect(dataRows()[0].textContent).not.toMatch(/\d{8,}/);
  });

  it("keeps the column headings available to assistive technology", async () => {
    await renderCalls([aCall()]);

    const headings = screen.getAllByRole("columnheader").map((heading) => heading.textContent);

    expect(headings).toEqual(["Started (IST)", "Customer", "Account", "Duration", "Status"]);
  });
});

describe("call list outbound marker", () => {
  beforeEach(() => apiGet.mockReset());

  it("marks an outbound call with 'Outbound reminder' and its campaign, with an icon", async () => {
    await renderCalls([aCall({ direction: "outbound", campaignName: "December reminders" })]);

    const marker = within(dataRows()[0]).getByText("Outbound reminder · December reminders");
    expect(marker.closest("span.flex")?.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it("does not mark an inbound call", async () => {
    await renderCalls([aCall({ direction: "inbound", campaignName: null })]);

    expect(screen.queryByText(/Outbound reminder/)).not.toBeInTheDocument();
  });

  it("does not mark an inbound call even if a campaign name came with it", async () => {
    await renderCalls([aCall({ direction: "inbound", campaignName: "December reminders" })]);

    expect(screen.queryByText(/Outbound reminder/)).not.toBeInTheDocument();
  });

  it("does not mark a call that has no direction", async () => {
    await renderCalls([aCall()]);

    expect(screen.queryByText(/Outbound reminder/)).not.toBeInTheDocument();
  });

  it("marks only the outbound call among several", async () => {
    await renderCalls([
      aCall({ id: "a", customerName: "Aarav Mehta", direction: "outbound", campaignName: "December reminders" }),
      aCall({ id: "b", customerName: "Diya Kapoor", direction: "inbound" }),
    ]);

    expect(within(dataRows()[0]).getByText(/Outbound reminder/)).toBeInTheDocument();
    expect(within(dataRows()[1]).queryByText(/Outbound reminder/)).not.toBeInTheDocument();
  });
});
