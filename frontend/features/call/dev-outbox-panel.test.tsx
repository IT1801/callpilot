import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { OutboxMessage } from "@/lib/api-schemas";
import { DevOutboxPanel } from "./dev-outbox-panel";

const message: OutboxMessage = {
  id: 1,
  toMaskedPhone: "+91 ••••• 55678",
  body: "Your CallPilot code is 482915.\nIt expires in 5 minutes.",
  sentAt: "2026-12-22T09:45:30Z",
};

describe("DevOutboxPanel", () => {
  it("is labelled 'Dev only' so nobody mistakes it for the customer's screen", () => {
    render(<DevOutboxPanel messages={[]} />);

    expect(screen.getByRole("region", { name: "Text messages" })).toHaveTextContent("Dev only");
  });

  it("says no texts were sent when the list is empty", () => {
    render(<DevOutboxPanel messages={[]} />);

    expect(screen.getByText("No texts have been sent to this customer yet.")).toBeVisible();
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
  });

  it("shows the masked phone number the text went to", () => {
    render(<DevOutboxPanel messages={[message]} />);

    expect(screen.getByText("To +91 ••••• 55678")).toBeVisible();
  });

  it("shows the body in monospace with its line break preserved", () => {
    render(<DevOutboxPanel messages={[message]} />);

    const body = screen.getByText(/Your CallPilot code is 482915/);
    expect(body).toHaveClass("font-mono", "whitespace-pre-wrap");
    expect(body.textContent).toBe(message.body);
  });

  it("shows the sent time in IST, not the browser's zone", () => {
    render(<DevOutboxPanel messages={[message]} />);

    const time = screen.getByText("15:15:30 IST");
    expect(time.tagName).toBe("TIME");
    expect(time).toHaveAttribute("datetime", message.sentAt);
    expect(time).toHaveClass("font-mono");
  });

  it("lists each text as its own entry in the order given", () => {
    const second = { ...message, id: 2, body: "Second text" };

    render(<DevOutboxPanel messages={[message, second]} />);

    const items = within(screen.getByRole("list", { name: "Sent text messages" })).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[1]).toHaveTextContent("Second text");
  });

  describe("screen-reader announcements", () => {
    const emptyStateText = "No texts have been sent to this customer yet.";

    function findLiveRegion(container: HTMLElement): HTMLElement {
      const regions = container.querySelectorAll<HTMLElement>("[aria-live]");
      expect(regions).toHaveLength(1);
      return regions[0];
    }

    it("announces newly arrived texts politely", () => {
      const { container } = render(<DevOutboxPanel messages={[message]} />);

      const liveRegion = findLiveRegion(container);
      expect(liveRegion).toHaveAttribute("aria-live", "polite");
      expect(within(liveRegion).getByRole("list", { name: "Sent text messages" })).toHaveTextContent(
        "Your CallPilot code is 482915.",
      );
    });

    it("keeps the empty-state text inside the live region", () => {
      const { container } = render(<DevOutboxPanel messages={[]} />);

      const liveRegion = findLiveRegion(container);
      expect(liveRegion).toHaveAttribute("aria-live", "polite");
      expect(within(liveRegion).getByText(emptyStateText)).toBeInTheDocument();
    });

    it("has no list while there are no messages", () => {
      const { container } = render(<DevOutboxPanel messages={[]} />);

      expect(within(findLiveRegion(container)).queryByRole("list")).not.toBeInTheDocument();
    });

    it("has exactly one live region, with no live region nested inside it, in both states", () => {
      const { container, rerender } = render(<DevOutboxPanel messages={[]} />);
      expect(container.querySelectorAll("[aria-live]")).toHaveLength(1);

      rerender(<DevOutboxPanel messages={[message]} />);

      const liveRegion = findLiveRegion(container);
      expect(liveRegion.querySelectorAll("[aria-live]")).toHaveLength(0);
    });

    it("reuses the same live region node when the first text arrives, so the first passcode is announced", () => {
      const { container, rerender } = render(<DevOutboxPanel messages={[]} />);
      const liveRegionBefore = findLiveRegion(container);

      rerender(<DevOutboxPanel messages={[message]} />);

      const liveRegionAfter = findLiveRegion(container);
      expect(liveRegionAfter).toBe(liveRegionBefore);
      expect(liveRegionBefore.isConnected).toBe(true);
      expect(within(liveRegionBefore).getByRole("list", { name: "Sent text messages" })).toBeInTheDocument();
      expect(within(liveRegionBefore).queryByText(emptyStateText)).not.toBeInTheDocument();
    });
  });

  describe("a block confirmation text", () => {
    const confirmation: OutboxMessage = {
      ...message,
      id: 3,
      body:
        "Nova Bank: your debit card ending 3052 and credit card ending 7716 were blocked at 22 Dec 2026, 14:05 IST. " +
        "Reference REF-K3M9Q2XA.",
    };

    it("shows the whole text with both cards and the reference", () => {
      render(<DevOutboxPanel messages={[confirmation]} />);

      const body = screen.getByText(/^Nova Bank: your debit card ending 3052/);
      expect(body.textContent).toBe(confirmation.body);
    });

    it("lets a long unbroken run of characters wrap instead of overflowing the panel", () => {
      const unbroken = { ...confirmation, body: `Reference REF-${"K3M9Q2XA".repeat(20)}` };

      render(<DevOutboxPanel messages={[unbroken]} />);

      expect(screen.getByText(/^Reference REF-/)).toHaveClass("break-words");
    });

    it("keeps each text as its own entry when a code text and a confirmation are both present", () => {
      render(<DevOutboxPanel messages={[message, confirmation]} />);

      const items = within(screen.getByRole("list", { name: "Sent text messages" })).getAllByRole("listitem");
      expect(items).toHaveLength(2);
      expect(items[0]).toHaveTextContent("Your CallPilot code is 482915.");
      expect(items[1]).toHaveTextContent("Reference REF-K3M9Q2XA.");
    });
  });
});
