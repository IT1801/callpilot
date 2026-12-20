import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TakeoverAnnouncer } from "./takeover-announcer";

describe("takeover announcer", () => {
  it("is a polite live region, so screen readers do not interrupt the supervisor", () => {
    render(<TakeoverAnnouncer announcement={null} />);

    expect(screen.getByRole("status")).toHaveAttribute("aria-live", "polite");
  });

  it("is empty until there is something to announce", () => {
    render(<TakeoverAnnouncer announcement={null} />);

    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });

  it("puts the announcement text in the live region", () => {
    render(<TakeoverAnnouncer announcement={{ id: 1, text: "Caller disconnected. The call has ended." }} />);

    expect(screen.getByRole("status")).toHaveTextContent("Caller disconnected. The call has ended.");
  });

  it("re-renders the text for a new announcement even when the words repeat", () => {
    const view = render(<TakeoverAnnouncer announcement={{ id: 1, text: "Call ended." }} />);
    const firstNode = screen.getByText("Call ended.");

    view.rerender(<TakeoverAnnouncer announcement={{ id: 2, text: "Call ended." }} />);

    expect(screen.getByText("Call ended.")).not.toBe(firstNode);
  });
});
