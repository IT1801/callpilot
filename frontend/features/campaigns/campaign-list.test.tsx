import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { aCampaign } from "./campaign-fixtures";
import { CampaignList } from "./campaign-list";

const apiGet = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));

describe("CampaignList", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("asks for the campaigns", async () => {
    apiGet.mockResolvedValue([]);

    render(<CampaignList />);
    await screen.findByText("No campaigns yet");

    expect(apiGet).toHaveBeenCalledWith("/campaigns");
  });

  it("shows the empty state, with one way to start a campaign, when there are none", async () => {
    apiGet.mockResolvedValue([]);

    render(<CampaignList />);

    expect(await screen.findByRole("heading", { name: "No campaigns yet" })).toBeInTheDocument();
    const links = screen.getAllByRole("link", { name: "New campaign" });
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", "/campaigns/new");
  });

  it("shows a loading state while the campaigns load", () => {
    apiGet.mockReturnValue(new Promise(() => {}));

    render(<CampaignList />);

    expect(screen.getByRole("status", { name: "Loading" })).toBeInTheDocument();
    expect(screen.queryByText("No campaigns yet")).not.toBeInTheDocument();
  });

  it("lists each campaign as a link to its page, with status, borrower count and IST created time", async () => {
    apiGet.mockResolvedValue([
      aCampaign({ id: "camp-2", name: "Late December", status: "running", borrowerCount: 12, createdAtIst: "2026-12-24T06:30:00Z" }),
    ]);

    render(<CampaignList />);

    const link = await screen.findByRole("link", { name: "Late December" });
    expect(link).toHaveAttribute("href", "/campaigns/camp-2");
    const row = link.closest("li") as HTMLElement;
    expect(within(row).getByText("Running")).toBeInTheDocument();
    expect(row).toHaveTextContent("12 borrowers");
    expect(row).toHaveTextContent("24 Dec 2026 12:00:00 IST");
  });

  it("keeps the order the server gives, which is newest first", async () => {
    apiGet.mockResolvedValue([aCampaign({ id: "b", name: "Newer" }), aCampaign({ id: "a", name: "Older" })]);

    render(<CampaignList />);
    await screen.findByText("Newer");

    const names = screen.getAllByRole("listitem").map((item) => within(item).getByRole("link").textContent);
    expect(names).toEqual(["Newer", "Older"]);
  });

  it("offers a New campaign link above the list once there are campaigns", async () => {
    apiGet.mockResolvedValue([aCampaign()]);

    render(<CampaignList />);
    await screen.findByText("December reminders");

    expect(screen.getByRole("link", { name: "New campaign" })).toHaveAttribute("href", "/campaigns/new");
  });

  it("shows the demo clock badge above the list when the server's clock is shifted", async () => {
    apiGet.mockImplementation((path: string) =>
      Promise.resolve(path === "/campaigns/clock" ? { isShifted: true, nowIst: "2026-12-24T06:30:00Z" } : [aCampaign()]),
    );

    render(<CampaignList />);

    expect(await screen.findByText(/Dev only: demo clock shifted/)).toBeInTheDocument();
  });

  it("shows an error with a Retry action when loading fails", async () => {
    apiGet.mockRejectedValue(new Error("boom"));

    render(<CampaignList />);

    expect(await screen.findByText("Couldn't load campaigns")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(screen.queryByText("No campaigns yet")).not.toBeInTheDocument();
  });

  it("loads again when Retry is pressed and shows the campaigns", async () => {
    const loadCampaigns = vi.fn().mockRejectedValueOnce(new Error("boom")).mockResolvedValueOnce([aCampaign()]);
    apiGet.mockImplementation((path: string) =>
      path === "/campaigns/clock" ? Promise.resolve({ isShifted: false, nowIst: "2026-12-24T06:30:00Z" }) : loadCampaigns(),
    );
    render(<CampaignList />);

    await userEvent.click(await screen.findByRole("button", { name: "Retry" }));

    expect(await screen.findByText("December reminders")).toBeInTheDocument();
    expect(screen.queryByText("Couldn't load campaigns")).not.toBeInTheDocument();
  });
});
