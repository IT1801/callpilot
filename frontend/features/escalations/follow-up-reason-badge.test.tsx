import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { EscalationReason } from "@/lib/api-schemas";
import { FollowUpReasonBadge } from "./follow-up-reason-badge";

describe("FollowUpReasonBadge", () => {
  it.each([
    ["dispute", "Dispute"],
    ["stop_calling", "Stop calling"],
  ] as const)("shows '%s' as '%s' with an icon as well as text", (reason, label) => {
    render(<FollowUpReasonBadge reason={reason} />);

    const badge = screen.getByText(label);
    expect(badge.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it.each<EscalationReason>([
    "human_requested",
    "consent_refused",
    "verification_failed",
    "unresolved",
    "passcode_expired",
    "card_block_failed",
    "fraud_review",
  ])("renders nothing for the reason %s", (reason) => {
    const { container } = render(<FollowUpReasonBadge reason={reason} />);

    expect(container).toBeEmptyDOMElement();
  });
});
