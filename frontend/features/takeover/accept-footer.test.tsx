import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { anEscalationDetail } from "@/features/escalations/escalation-fixtures";
import { AcceptFooter } from "./accept-footer";
import { initialTakeoverState, type TakeoverState } from "./takeover-state";
import { aTakeoverController } from "./takeover-fixtures";

function renderFooter(
  escalation = anEscalationDetail(),
  state: Partial<TakeoverState> = {},
  start = vi.fn().mockResolvedValue(undefined),
) {
  const takeover = aTakeoverController({ state: { ...initialTakeoverState, ...state }, start });
  render(<AcceptFooter escalation={escalation} takeover={takeover} />);
  return { start };
}

const acceptButton = () => screen.getByRole("button", { name: "Accept and take over" });

describe("accept footer", () => {
  it("lets the supervisor accept a waiting escalation with a click", async () => {
    const { start } = renderFooter(anEscalationDetail({ id: "esc-7" }));

    await userEvent.click(acceptButton());

    expect(start).toHaveBeenCalledWith("esc-7");
  });

  it("accepts the same escalation with the A key", async () => {
    const { start } = renderFooter(anEscalationDetail({ id: "esc-7" }));

    await userEvent.keyboard("a");

    expect(start).toHaveBeenCalledWith("esc-7");
  });

  it("advertises the A shortcut to assistive technology", () => {
    renderFooter();

    expect(acceptButton()).toHaveAttribute("aria-keyshortcuts", "A");
  });

  it("shows no reason while accepting is possible", () => {
    renderFooter();

    expect(acceptButton()).toBeEnabled();
    expect(document.getElementById("takeover-reason")).toBeEmptyDOMElement();
  });

  it("is disabled on a callback-needed escalation, saying the caller has left the call", async () => {
    const { start } = renderFooter(anEscalationDetail({ status: "callback_needed" }));

    await userEvent.keyboard("a");
    await userEvent.click(acceptButton());

    expect(acceptButton()).toBeDisabled();
    expect(screen.getByText("Caller has left the call")).toBeInTheDocument();
    expect(start).not.toHaveBeenCalled();
  });

  it("explains the disabled button to screen readers through the reason", () => {
    renderFooter(anEscalationDetail({ status: "callback_needed" }));

    expect(acceptButton()).toHaveAccessibleDescription("Caller has left the call");
  });

  it("is disabled when another supervisor has the call, naming them", () => {
    renderFooter(anEscalationDetail({ status: "taken_over", takenOverBy: "Meera Iyer" }));

    expect(acceptButton()).toBeDisabled();
    expect(screen.getByText("Already taken over by Meera Iyer")).toBeInTheDocument();
  });

  it("is disabled for a supervisor already in a takeover, saying why, and the A key does nothing", async () => {
    const active = {
      escalationId: "esc-other",
      callId: "call-other",
      customerName: "Diya Kapoor",
      recordingReminder: false,
      usesMicrophone: true,
      startedAtMs: 0,
      undoDeadlineMs: 8_000,
      stage: "live" as const,
      endReason: null,
      isEnding: false,
      actionError: null,
    };
    const { start } = renderFooter(anEscalationDetail(), { active });

    await userEvent.keyboard("a");

    expect(acceptButton()).toBeDisabled();
    expect(screen.getByText("You're already in a takeover. End that call before accepting another.")).toBeInTheDocument();
    expect(start).not.toHaveBeenCalled();
  });

  it("is disabled while a start is already under way", () => {
    renderFooter(anEscalationDetail(), { startingEscalationId: "esc-1" });

    expect(acceptButton()).toBeDisabled();
    expect(screen.getByText("Starting the takeover…")).toBeInTheDocument();
  });

  it("shows why a start failed as an alert for this escalation", () => {
    renderFooter(anEscalationDetail({ id: "esc-1" }), {
      startFailure: { escalationId: "esc-1", message: "Microphone access was blocked." },
    });

    expect(screen.getByRole("alert")).toHaveTextContent("Microphone access was blocked.");
  });

  it("keeps a failure on another escalation out of this one", () => {
    renderFooter(anEscalationDetail({ id: "esc-1" }), {
      startFailure: { escalationId: "esc-2", message: "Microphone access was blocked." },
    });

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("does not say the same thing twice when the failure is the disabled reason", () => {
    renderFooter(anEscalationDetail({ id: "esc-1", status: "taken_over", takenOverBy: "Meera Iyer" }), {
      startFailure: { escalationId: "esc-1", message: "Already taken over by Meera Iyer" },
    });

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("puts focus back on the button when the escalation returns to the inbox", () => {
    renderFooter(anEscalationDetail({ id: "esc-1" }), { returnedEscalationId: "esc-1" });

    expect(acceptButton()).toHaveFocus();
  });

  it("does not steal focus for a different escalation", () => {
    renderFooter(anEscalationDetail({ id: "esc-1" }), { returnedEscalationId: "esc-2" });

    expect(acceptButton()).not.toHaveFocus();
  });
});
