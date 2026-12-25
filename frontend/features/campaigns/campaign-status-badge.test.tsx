import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { CampaignStatus } from "@/lib/api-schemas";
import { CampaignStatusBadge } from "./campaign-status-badge";

describe("CampaignStatusBadge", () => {
  it.each<[CampaignStatus, string]>([
    ["ready", "Ready"],
    ["running", "Running"],
    ["stopped", "Stopped"],
    ["finished", "Finished"],
  ])("shows %s as the text %s", (status, label) => {
    render(<CampaignStatusBadge status={status} />);

    expect(screen.getByText(label)).toBeInTheDocument();
  });

  it.each<CampaignStatus>(["ready", "running", "stopped", "finished"])("pairs the %s text with an icon", (status) => {
    const { container } = render(<CampaignStatusBadge status={status} />);

    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it("uses a different icon for each status", () => {
    const icons = (["ready", "running", "stopped", "finished"] as CampaignStatus[]).map((status) => {
      const { container, unmount } = render(<CampaignStatusBadge status={status} />);
      const markup = container.querySelector("svg")?.innerHTML;
      unmount();
      return markup;
    });

    expect(new Set(icons).size).toBe(4);
  });
});
