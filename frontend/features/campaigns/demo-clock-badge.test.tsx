import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DemoClockBadge } from "./demo-clock-badge";

const apiGet = vi.fn();

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));

describe("DemoClockBadge", () => {
  beforeEach(() => {
    apiGet.mockReset();
  });

  it("asks the server for the clock", async () => {
    apiGet.mockResolvedValue({ isShifted: true, nowIst: "2026-12-24T06:30:00Z" });

    render(<DemoClockBadge />);
    await screen.findByText(/Dev only: demo clock shifted/);

    expect(apiGet).toHaveBeenCalledWith("/campaigns/clock");
  });

  it("says in text that the demo clock is shifted, with the shifted time in IST", async () => {
    apiGet.mockResolvedValue({ isShifted: true, nowIst: "2026-12-24T06:30:00Z" });

    render(<DemoClockBadge />);

    const badge = (await screen.findByText(/Dev only: demo clock shifted/)).closest("span, div") as HTMLElement;
    expect(badge).toHaveTextContent("Dev only: demo clock shifted");
    expect(badge).toHaveTextContent("24 Dec 2026 12:00:00 IST");
  });

  it("marks the shifted time as a machine-readable time", async () => {
    apiGet.mockResolvedValue({ isShifted: true, nowIst: "2026-12-24T06:30:00Z" });

    render(<DemoClockBadge />);

    expect((await screen.findByText(/12:00:00 IST/)).tagName).toBe("TIME");
    expect(screen.getByText(/12:00:00 IST/)).toHaveAttribute("datetime", "2026-12-24T06:30:00Z");
  });

  it("shows an icon as well as text, hidden from assistive technology", async () => {
    apiGet.mockResolvedValue({ isShifted: true, nowIst: "2026-12-24T06:30:00Z" });

    const { container } = render(<DemoClockBadge />);
    await screen.findByText(/Dev only: demo clock shifted/);

    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it("renders nothing when the clock is not shifted", async () => {
    apiGet.mockResolvedValue({ isShifted: false, nowIst: "2026-12-24T06:30:00Z" });

    const { container } = render(<DemoClockBadge />);
    await vi.waitFor(() => expect(apiGet).toHaveBeenCalled());

    expect(container).toBeEmptyDOMElement();
  });

  it("renders nothing when the clock cannot be fetched", async () => {
    apiGet.mockRejectedValue(new Error("boom"));

    const { container } = render(<DemoClockBadge />);
    await vi.waitFor(() => expect(apiGet).toHaveBeenCalled());

    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
