import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { aCampaignDetail } from "./campaign-fixtures";
import { CampaignProgress } from "./campaign-progress";

const counts = { connected: 4, noAnswer: 3, failed: 2, optedOut: 1, promiseToPay: 5 };

describe("CampaignProgress", () => {
  it("shows how many borrowers have been called out of the total", () => {
    render(<CampaignProgress detail={aCampaignDetail({ attempted: 2, total: 5 })} />);

    expect(screen.getByText("2 / 5 borrowers")).toBeInTheDocument();
  });

  it("exposes the progress to assistive technology with its range, value and a spoken value", () => {
    render(<CampaignProgress detail={aCampaignDetail({ attempted: 2, total: 5 })} />);

    const bar = screen.getByRole("progressbar");
    expect(bar).toHaveAttribute("aria-valuemin", "0");
    expect(bar).toHaveAttribute("aria-valuemax", "5");
    expect(bar).toHaveAttribute("aria-valuenow", "2");
    expect(bar).toHaveAttribute("aria-valuetext", "2 / 5 borrowers");
  });

  it("fills the bar in proportion to the borrowers called", () => {
    render(<CampaignProgress detail={aCampaignDetail({ attempted: 1, total: 4 })} />);

    expect(screen.getByRole("progressbar").firstElementChild).toHaveStyle({ width: "25%" });
  });

  it("shows an empty bar, not a broken one, when the campaign has no borrowers", () => {
    render(<CampaignProgress detail={aCampaignDetail({ attempted: 0, total: 0 })} />);

    const bar = screen.getByRole("progressbar");
    expect(bar).toHaveAttribute("aria-valuemax", "0");
    expect(bar).toHaveAttribute("aria-valuenow", "0");
    expect(bar.firstElementChild).toHaveStyle({ width: "0%" });
    expect(screen.getByText("0 / 0 borrowers")).toBeInTheDocument();
  });

  it("never fills the bar past full", () => {
    render(<CampaignProgress detail={aCampaignDetail({ attempted: 7, total: 5 })} />);

    expect(screen.getByRole("progressbar").firstElementChild).toHaveStyle({ width: "100%" });
  });

  it("shows how many calls were made", () => {
    render(<CampaignProgress detail={aCampaignDetail({ callsMade: 9 })} />);

    expect(screen.getByText(/Calls made:/)).toHaveTextContent("Calls made: 9");
  });

  it("counts calls made separately from borrowers called", () => {
    render(<CampaignProgress detail={aCampaignDetail({ attempted: 2, total: 5, callsMade: 6 })} />);

    expect(screen.getByText("2 / 5 borrowers")).toBeInTheDocument();
    expect(screen.getByText(/Calls made:/)).toHaveTextContent("Calls made: 6");
  });

  it("shows the five outcomes, in order, each with its own count", () => {
    render(<CampaignProgress detail={aCampaignDetail({ outcomeCounts: counts })} />);

    const outcomes = within(screen.getByRole("list", { name: "Call outcomes" })).getAllByRole("listitem");
    expect(outcomes.map((item) => item.textContent)).toEqual([
      "Connected4",
      "No answer3",
      "Failed2",
      "Opted out1",
      "Promise to pay5",
    ]);
  });

  it("shows zero for an outcome nobody has had", () => {
    render(<CampaignProgress detail={aCampaignDetail()} />);

    const outcomes = within(screen.getByRole("list", { name: "Call outcomes" })).getAllByRole("listitem");
    expect(outcomes.map((item) => item.textContent)).toEqual([
      "Connected0",
      "No answer0",
      "Failed0",
      "Opted out0",
      "Promise to pay0",
    ]);
  });

  it("gives every outcome badge an icon as well as text, so colour is never the only cue", () => {
    render(<CampaignProgress detail={aCampaignDetail({ outcomeCounts: counts })} />);

    const outcomes = within(screen.getByRole("list", { name: "Call outcomes" })).getAllByRole("listitem");
    for (const outcome of outcomes) {
      expect(outcome.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    }
  });
});
