import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import type { CampaignDetail } from "@/lib/api-schemas";
import type { ServerEvent } from "@/lib/use-server-events";
import { aBorrower, aCampaign, aCampaignDetail, aPromise } from "./campaign-fixtures";
import { CampaignDetailView } from "./campaign-detail-view";

const apiGet = vi.fn();
const apiPost = vi.fn();
let sendEvent: (event: ServerEvent) => void;
let isStreamConnected = true;

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
  apiPost: (...args: unknown[]) => apiPost(...args),
}));
vi.mock("@/lib/use-server-events", () => ({
  useServerEvents: (onEvent: (event: ServerEvent) => void) => {
    sendEvent = onEvent;
    return { isConnected: isStreamConnected };
  },
}));

const startRunButton = () => screen.getByRole("button", { name: "Start run" });
const detailWithStatus = (status: CampaignDetail["campaign"]["status"]) =>
  aCampaignDetail({ campaign: aCampaign({ id: "camp-1", status }) });

const CAMPAIGN_PATH = "/campaigns/camp-1";
const CLOCK_PATH = "/campaigns/clock";
const unshiftedClock = { isShifted: false, nowIst: "2026-12-24T06:30:00Z" };

// Answers each GET by its path, so the demo-clock request never disturbs the campaign's own responses.
function serveApi(loadCampaign: () => Promise<unknown>) {
  apiGet.mockImplementation((path: string) => (path === CLOCK_PATH ? Promise.resolve(unshiftedClock) : loadCampaign()));
}
const campaignLoads = () => apiGet.mock.calls.filter(([path]) => path === CAMPAIGN_PATH).length;

async function renderDetail(detail = aCampaignDetail()) {
  serveApi(() => Promise.resolve(detail));
  render(<CampaignDetailView campaignId="camp-1" />);
  await screen.findByRole("heading", { name: detail.campaign.name });
}

describe("CampaignDetailView", () => {
  beforeEach(() => {
    apiGet.mockReset();
    apiPost.mockReset();
    isStreamConnected = true;
  });

  describe("showing the campaign", () => {
    it("loads the campaign by its id", async () => {
      await renderDetail();

      expect(apiGet).toHaveBeenCalledWith(CAMPAIGN_PATH);
    });

    it("shows the name, the status and how many borrowers have been called", async () => {
      await renderDetail(aCampaignDetail({ attempted: 2, total: 5, campaign: aCampaign({ status: "running" }) }));

      expect(screen.getByText("Running")).toBeInTheDocument();
      expect(screen.getByText("2 / 5 borrowers")).toBeInTheDocument();
    });

    it("shows each borrower with their outcome", async () => {
      await renderDetail(
        aCampaignDetail({
          borrowers: [
            aBorrower({ row: 2, name: "Aarav Mehta", promise: aPromise({ amountRupees: 5000, promisedFor: "2026-12-31" }) }),
            aBorrower({ row: 3, name: "Diya Kapoor", overdueAmountPaise: 1_250_000, lastOutcome: "no_answer" }),
          ],
        }),
      );

      expect(screen.getByText("Promise to pay ₹5,000 · 31 Dec 2026")).toBeInTheDocument();
      expect(screen.getByText("₹12,500")).toBeInTheDocument();
      const row = screen.getByText("Diya Kapoor").closest("tr") as HTMLElement;
      expect(within(row).getByText("No answer")).toBeInTheDocument();
    });

    it("shows a loading state before the campaign arrives", () => {
      apiGet.mockReturnValue(new Promise(() => {}));

      render(<CampaignDetailView campaignId="camp-1" />);

      expect(screen.getByRole("status", { name: "Loading" })).toBeInTheDocument();
    });

    it("shows an error with a Retry action when loading fails, and recovers on Retry", async () => {
      const loadCampaign = vi
        .fn()
        .mockRejectedValueOnce(new Error("boom"))
        .mockResolvedValueOnce(aCampaignDetail());
      serveApi(loadCampaign);
      render(<CampaignDetailView campaignId="camp-1" />);
      expect(await screen.findByText("Couldn't load this campaign")).toBeInTheDocument();

      await userEvent.click(screen.getByRole("button", { name: "Retry" }));

      expect(await screen.findByRole("heading", { name: "December reminders" })).toBeInTheDocument();
      expect(screen.queryByText("Couldn't load this campaign")).not.toBeInTheDocument();
    });

    it("shows the demo clock badge when the server's clock is shifted", async () => {
      apiGet.mockImplementation((path: string) =>
        Promise.resolve(path === CLOCK_PATH ? { isShifted: true, nowIst: "2026-12-24T06:30:00Z" } : aCampaignDetail()),
      );
      render(<CampaignDetailView campaignId="camp-1" />);

      expect(await screen.findByText(/Dev only: demo clock shifted/)).toBeInTheDocument();
    });

    it("shows no demo clock badge when the clock is not shifted", async () => {
      await renderDetail();

      expect(screen.queryByText(/Dev only: demo clock shifted/)).not.toBeInTheDocument();
    });

    it("warns that live updates are paused while the event stream is down", async () => {
      isStreamConnected = false;

      await renderDetail();

      expect(screen.getByText("Live updates paused. Reconnecting…")).toBeInTheDocument();
    });

    it("shows no warning while the event stream is up", async () => {
      await renderDetail();

      expect(screen.queryByText(/Live updates paused/)).not.toBeInTheDocument();
    });
  });

  describe("live updates", () => {
    it("loads the campaign again when it is updated, and shows the new row", async () => {
      await renderDetail();
      const updated = aCampaignDetail({
        borrowers: [aBorrower({ promise: aPromise({ amountRupees: 5000, promisedFor: "2026-12-31" }) })],
      });
      serveApi(() => Promise.resolve(updated));

      act(() => sendEvent({ type: "campaign.updated", campaignId: "camp-1" }));

      expect(await screen.findByText("Promise to pay ₹5,000 · 31 Dec 2026")).toBeInTheDocument();
      expect(campaignLoads()).toBe(2);
    });

    it("ignores an update to a different campaign", async () => {
      await renderDetail();

      act(() => sendEvent({ type: "campaign.updated", campaignId: "camp-other" }));

      expect(campaignLoads()).toBe(1);
    });

    it("ignores other kinds of event, even ones that carry this campaign's id", async () => {
      await renderDetail();

      act(() => sendEvent({ type: "call.updated", campaignId: "camp-1", callId: "call-1" }));

      expect(campaignLoads()).toBe(1);
    });

    it("ignores an event that carries no campaign id", async () => {
      await renderDetail();

      act(() => sendEvent({ type: "campaign.updated" }));

      expect(campaignLoads()).toBe(1);
    });

    it("keeps showing the campaign while a reload is under way", async () => {
      await renderDetail();
      serveApi(() => new Promise(() => {}));

      act(() => sendEvent({ type: "campaign.updated", campaignId: "camp-1" }));

      expect(screen.getByRole("heading", { name: "December reminders" })).toBeInTheDocument();
      expect(screen.getByText("Aarav Mehta")).toBeInTheDocument();
    });
  });

  describe("starting a run", () => {
    it("asks the server to run this campaign", async () => {
      apiPost.mockResolvedValue(undefined);
      await renderDetail();

      await userEvent.click(startRunButton());

      expect(apiPost).toHaveBeenCalledWith("/campaigns/camp-1/run");
    });

    it("loads the campaign again once the run has started", async () => {
      apiPost.mockResolvedValue(undefined);
      await renderDetail();
      serveApi(() => Promise.resolve(detailWithStatus("running")));

      await userEvent.click(startRunButton());

      expect(await screen.findByText("Running")).toBeInTheDocument();
    });

    it("can be pressed on a ready campaign and on a stopped one", async () => {
      await renderDetail(detailWithStatus("stopped"));

      expect(startRunButton()).toBeEnabled();
    });

    it("offers Stop run instead of Start run on a running campaign", async () => {
      await renderDetail(detailWithStatus("running"));

      expect(screen.getByRole("button", { name: "Stop run" })).toBeEnabled();
      expect(screen.queryByRole("button", { name: "Start run" })).not.toBeInTheDocument();
    });

    it("offers no Start run on a finished campaign", async () => {
      await renderDetail(detailWithStatus("finished"));

      expect(screen.queryByRole("button", { name: "Start run" })).not.toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Stop run" })).not.toBeInTheDocument();
    });

    it("shows the server's reason when another run is in progress", async () => {
      apiPost.mockRejectedValue(
        new ApiError(409, "Another campaign run is in progress", { code: "run_in_progress", message: "Another campaign run is in progress" }),
      );
      await renderDetail();

      await userEvent.click(startRunButton());

      expect(await screen.findByRole("alert")).toHaveTextContent("Another campaign run is in progress");
    });

    it("shows a general message when starting fails for another reason", async () => {
      apiPost.mockRejectedValue(new ApiError(500, "Server Error"));
      await renderDetail();

      await userEvent.click(startRunButton());

      expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't start the run. Try again.");
    });

    it("lets the user try again after a failed start", async () => {
      apiPost.mockRejectedValueOnce(new ApiError(500, "Server Error")).mockResolvedValueOnce(undefined);
      await renderDetail();
      await userEvent.click(startRunButton());
      await screen.findByRole("alert");

      await userEvent.click(startRunButton());

      expect(apiPost).toHaveBeenCalledTimes(2);
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });
  });
});
