import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import type { EscalationDetail } from "@/lib/api-schemas";
import { aTakeoverController } from "@/features/takeover/takeover-fixtures";
import { anEscalationDetail } from "./escalation-fixtures";
import { HandoverPacket } from "./handover-packet";

const apiGet = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));

async function renderPacket(detail: EscalationDetail = anEscalationDetail(), props: { nowMs?: number } = {}) {
  apiGet.mockResolvedValue(detail);
  const view = render(<HandoverPacket escalationId={detail.id} refreshToken={0} nowMs={props.nowMs ?? Date.now()} takeover={aTakeoverController()} />);
  await screen.findByRole("heading", { name: detail.customerName });
  return view;
}

describe("handover packet", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("loads the escalation that was selected", async () => {
    await renderPacket(anEscalationDetail({ id: "esc-42" }));

    expect(apiGet).toHaveBeenCalledWith("/escalations/esc-42");
  });

  it("shows the customer, masked account, tier, status and reason up top", async () => {
    await renderPacket(anEscalationDetail({ tier: "T1", status: "waiting" }));

    const packet = screen.getByRole("region", { name: "Handover summary" });
    expect(packet).toHaveTextContent("Aarav Mehta");
    expect(packet).toHaveTextContent("XXXX 4821");
    expect(packet).toHaveTextContent("T1 Basic");
    expect(packet).toHaveTextContent("Waiting");
    expect(packet).toHaveTextContent("The caller asked to speak to a person.");
  });

  it("shows how long the caller has waited, counted from when the packet arrived", async () => {
    vi.spyOn(Date, "now").mockReturnValue(1_000_000);
    const view = await renderPacket(anEscalationDetail({ waitSeconds: 134 }), { nowMs: 1_000_000 });
    expect(screen.getByText("Waiting 02:14")).toBeInTheDocument();

    view.rerender(<HandoverPacket escalationId="esc-1" refreshToken={0} nowMs={1_006_000} takeover={aTakeoverController()} />);

    expect(screen.getByText("Waiting 02:20")).toBeInTheDocument();
  });

  it("shows a callback's wait as Waited and does not tick it up", async () => {
    vi.spyOn(Date, "now").mockReturnValue(1_000_000);
    const view = await renderPacket(anEscalationDetail({ status: "callback_needed", waitSeconds: 134 }), { nowMs: 1_000_000 });
    expect(screen.getByText("Waited 02:14")).toBeInTheDocument();

    view.rerender(<HandoverPacket escalationId="esc-1" refreshToken={0} nowMs={1_600_000} takeover={aTakeoverController()} />);

    expect(screen.getByText("Waited 02:14")).toBeInTheDocument();
    expect(screen.queryByText(/Waiting/)).not.toBeInTheDocument();
  });

  it("labels the AI summary as written by CallPilot AI", async () => {
    await renderPacket();

    expect(screen.getByText("Written by CallPilot AI")).toBeInTheDocument();
    expect(screen.getByText("The caller asked for a person after the agent could not help.")).toBeInTheDocument();
  });

  it("shows the verification timeline, what the agent tried, the last turns and the next step", async () => {
    await renderPacket();

    for (const heading of ["Verification timeline", "What the agent tried", "Last turns", "Suggested next step"]) {
      expect(screen.getByRole("heading", { name: heading })).toBeInTheDocument();
    }
    expect(screen.getByText("Told the caller their available balance")).toBeInTheDocument();
    expect(screen.getByText("a person please")).toBeInTheDocument();
    expect(screen.getByText("Ask how you can help and carry on from what the agent covered.")).toBeInTheDocument();
  });

  it("shows no outbound reminder section on an inbound packet", async () => {
    await renderPacket(anEscalationDetail());

    expect(screen.queryByRole("heading", { name: "Outbound reminder" })).not.toBeInTheDocument();
    expect(screen.queryByText(/Not verified: don't discuss the loan/)).not.toBeInTheDocument();
  });

  it("shows the campaign, overdue amount and the not-verified warning on an outbound packet below T2", async () => {
    const detail = anEscalationDetail();
    await renderPacket({
      ...detail,
      handoverSummary: {
        ...detail.handoverSummary,
        outbound: {
          campaignName: "December reminders",
          overdueAmountLabel: "₹36,900",
          promiseStatusLabel: "No promise yet",
          isVerifiedForLoan: false,
        },
      },
    });

    expect(screen.getByRole("heading", { name: "Outbound reminder" })).toBeInTheDocument();
    expect(screen.getByText("December reminders")).toBeInTheDocument();
    expect(screen.getByText("₹36,900")).toBeInTheDocument();
    expect(screen.getByText("Not verified: don't discuss the loan")).toBeInTheDocument();
  });

  it.each([
    ["dispute", "Dispute"],
    ["stop_calling", "Stop calling"],
  ] as const)("shows a '%s' escalation's badge in the packet header", async (reason, label) => {
    await renderPacket(anEscalationDetail({ reason, status: "callback_needed" }));

    const header = screen.getByRole("heading", { name: "Aarav Mehta" }).closest("header") as HTMLElement;
    expect(header).toHaveTextContent(label);
    expect(header).toHaveTextContent("Callback needed");
  });

  it("shows no dispute or stop-calling badge in the packet of an ordinary escalation", async () => {
    await renderPacket(anEscalationDetail({ reason: "human_requested" }));

    expect(screen.queryByText("Dispute")).not.toBeInTheDocument();
    expect(screen.queryByText("Stop calling")).not.toBeInTheDocument();
  });

  it("offers no control to lift a dispute or stop-calling hold", async () => {
    await renderPacket(anEscalationDetail({ reason: "dispute", status: "callback_needed" }));

    const controls = [...screen.queryAllByRole("button"), ...screen.queryAllByRole("link")];
    expect(controls.filter((control) => /lift|release|remove.*hold|clear.*hold/i.test(control.textContent ?? ""))).toEqual([]);
  });

  it("links to the full transcript of the call", async () => {
    await renderPacket(anEscalationDetail({ callId: "call-77" }));

    expect(screen.getByRole("link", { name: "Open full transcript" })).toHaveAttribute("href", "/calls/call-77");
  });

  it("offers Accept and take over while the caller waits", async () => {
    await renderPacket(anEscalationDetail({ status: "waiting" }));

    expect(screen.getByRole("button", { name: "Accept and take over" })).toBeEnabled();
  });

  it("says the caller has left the call when a callback is needed", async () => {
    await renderPacket(anEscalationDetail({ status: "callback_needed" }));

    const accept = screen.getByRole("button", { name: "Accept and take over" });
    expect(accept).toBeDisabled();
    expect(accept).toHaveAccessibleDescription("Caller has left the call");
    expect(screen.getByText("Callback needed", { selector: "span, div" })).toBeInTheDocument();
  });

  it("shows empty states instead of blank sections when nothing was recorded", async () => {
    const detail = anEscalationDetail();
    detail.handoverSummary = { ...detail.handoverSummary, verificationTimeline: [], agentActions: [], lastTurns: [] };

    await renderPacket(detail);

    expect(screen.getByText("No verification checks were made on this call.")).toBeInTheDocument();
    expect(screen.getByText("The agent didn't take any actions before handing over.")).toBeInTheDocument();
    expect(screen.getByText("The caller hasn't said anything yet.")).toBeInTheDocument();
  });

  it("says the escalation was not found when the server returns 404", async () => {
    apiGet.mockRejectedValue(new ApiError(404, "Escalation not found."));

    render(<HandoverPacket escalationId="gone" refreshToken={0} nowMs={0} takeover={aTakeoverController()} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Escalation not found");
  });

  it("offers a retry when the summary cannot be loaded, and loads it again", async () => {
    apiGet.mockRejectedValueOnce(new ApiError(500, "boom"));
    apiGet.mockResolvedValue(anEscalationDetail());
    render(<HandoverPacket escalationId="esc-1" refreshToken={0} nowMs={0} takeover={aTakeoverController()} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load the handover summary");

    screen.getByRole("button", { name: "Retry" }).click();

    expect(await screen.findByRole("heading", { name: "Aarav Mehta" })).toBeInTheDocument();
  });

  it("loads the summary again when told the escalation changed", async () => {
    const view = await renderPacket(anEscalationDetail({ status: "waiting" }));
    apiGet.mockResolvedValue(anEscalationDetail({ status: "callback_needed" }));

    view.rerender(<HandoverPacket escalationId="esc-1" refreshToken={1} nowMs={Date.now()} takeover={aTakeoverController()} />);

    await waitFor(() => expect(apiGet).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole("button", { name: "Accept and take over" })).toHaveAccessibleDescription(
      "Caller has left the call",
    );
  });

  it("does not reload on first render because of the refresh token", async () => {
    await renderPacket();

    expect(apiGet).toHaveBeenCalledTimes(1);
  });
});
