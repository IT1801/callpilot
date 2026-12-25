import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiGet } from "@/lib/api";
import type { CallDetail, Turn } from "@/lib/api-schemas";
import { CallDetailView } from "./call-detail-view";

vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), apiGet: vi.fn() }));
vi.mock("@/lib/use-server-events", () => ({ useServerEvents: vi.fn() }));
vi.mock("next/link", () => ({ default: ({ children, ...rest }: React.ComponentProps<"a">) => <a {...rest}>{children}</a> }));

const timings = null;
const turn = (overrides: Partial<Turn>): Turn => ({
  speaker: "ai",
  text: "Hello",
  offsetMs: 0,
  timings,
  ...overrides,
});

function callWith(turns: Turn[], tier: CallDetail["tier"] = "T2"): CallDetail {
  return {
    id: "call-1",
    customerName: "Diya Kapoor",
    maskedAccount: "•••• 4821",
    status: "Completed",
    tier,
    startedAt: "2026-12-22T09:45:30Z",
    endedAt: "2026-12-22T09:50:30Z",
    turns,
  } as CallDetail;
}

describe("Call detail page: stored turns", () => {
  beforeEach(() => vi.mocked(apiGet).mockReset());

  it("shows the Card blocked action card on the turn that blocked the card", async () => {
    vi.mocked(apiGet).mockResolvedValue(
      callWith([
        turn({ speaker: "customer", text: "Yes, block it", offsetMs: 500, action: null }),
        turn({
          text: "Your card is blocked.",
          offsetMs: 1500,
          action: { kind: "card_blocked", reference: "REF-YRSMHQ2A", cards: [{ type: "debit", lastFour: "6183" }] },
        }),
      ]),
    );

    render(<CallDetailView callId="call-1" />);

    const card = await screen.findByTestId("card-blocked-action");
    expect(within(card).getByText("Debit card ending 6183")).toBeVisible();
    expect(within(card).getByText("REF-YRSMHQ2A")).toBeVisible();
    expect(screen.getAllByTestId("card-blocked-action")).toHaveLength(1);
  });

  it("shows no action card for turns whose action is null", async () => {
    vi.mocked(apiGet).mockResolvedValue(callWith([turn({ action: null })]));

    render(<CallDetailView callId="call-1" />);

    await screen.findByText("Hello");
    expect(screen.queryByTestId("card-blocked-action")).not.toBeInTheDocument();
  });

  it("shows no action card for turns from an older call that have no action field", async () => {
    vi.mocked(apiGet).mockResolvedValue(callWith([turn({})]));

    render(<CallDetailView callId="call-1" />);

    await screen.findByText("Hello");
    expect(screen.queryByTestId("card-blocked-action")).not.toBeInTheDocument();
  });

  it("labels a call that reached T2 as T2 Verified", async () => {
    vi.mocked(apiGet).mockResolvedValue(callWith([turn({})], "T2"));

    render(<CallDetailView callId="call-1" />);

    expect(await screen.findByText("T2 Verified")).toBeVisible();
  });
});

describe("Call detail page: direction", () => {
  beforeEach(() => vi.mocked(apiGet).mockReset());

  it("marks an outbound call with 'Outbound reminder' and the campaign name", async () => {
    vi.mocked(apiGet).mockResolvedValue({ ...callWith([]), direction: "outbound", campaignName: "December reminders" });

    render(<CallDetailView callId="call-1" />);

    expect(await screen.findByText("Outbound reminder · December reminders")).toBeVisible();
  });

  it("does not mark an inbound call as an outbound reminder", async () => {
    vi.mocked(apiGet).mockResolvedValue({ ...callWith([]), direction: "inbound", campaignName: null });

    render(<CallDetailView callId="call-1" />);
    await screen.findByRole("heading", { name: "Diya Kapoor" });

    expect(screen.queryByText(/Outbound reminder/)).not.toBeInTheDocument();
  });

  it("does not mark an inbound call as an outbound reminder even if a campaign name came with it", async () => {
    vi.mocked(apiGet).mockResolvedValue({ ...callWith([]), direction: "inbound", campaignName: "December reminders" });

    render(<CallDetailView callId="call-1" />);
    await screen.findByRole("heading", { name: "Diya Kapoor" });

    expect(screen.queryByText(/Outbound reminder/)).not.toBeInTheDocument();
  });

  it("treats a call with no direction as inbound", async () => {
    vi.mocked(apiGet).mockResolvedValue(callWith([]));

    render(<CallDetailView callId="call-1" />);
    await screen.findByRole("heading", { name: "Diya Kapoor" });

    expect(screen.queryByText(/Outbound reminder/)).not.toBeInTheDocument();
  });
});
