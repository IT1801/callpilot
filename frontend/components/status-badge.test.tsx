import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TierBadge } from "./status-badge";

describe("TierBadge", () => {
  it.each([
    ["T0", "T0 Unverified"],
    ["T1", "T1 Basic"],
    ["T2", "T2 Verified"],
  ] as const)("labels %s as '%s'", (tier, label) => {
    render(<TierBadge tier={tier} />);

    expect(screen.getByText(label)).toBeVisible();
  });

  it("styles T2 Verified in the T2 colour, not the T1 one", () => {
    render(<TierBadge tier="T2" />);

    const badge = screen.getByText("T2 Verified");
    expect(badge).toHaveClass("text-t2", "bg-t2-tint");
    expect(badge).not.toHaveClass("text-t1");
  });

  it("does not rely on colour alone because every tier carries text", () => {
    const { container } = render(<TierBadge tier="T2" />);

    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });
});
