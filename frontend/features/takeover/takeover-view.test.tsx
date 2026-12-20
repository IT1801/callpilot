import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { act } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { initialTakeoverState, type ActiveTakeover } from "./takeover-state";
import { aTakeoverController } from "./takeover-fixtures";
import { TakeoverView } from "./takeover-view";
import type { TranscriptLine } from "@/components/transcript";

let transcript: TranscriptLine[] = [];
vi.mock("./use-call-transcript", () => ({ useCallTranscript: () => transcript }));

function anActiveTakeover(overrides: Partial<ActiveTakeover> = {}): ActiveTakeover {
  return {
    escalationId: "esc-1",
    callId: "call-1",
    customerName: "Aarav Mehta",
    recordingReminder: false,
    usesMicrophone: true,
    startedAtMs: Date.now(),
    undoDeadlineMs: Date.now() + 8_000,
    stage: "live",
    endReason: null,
    isEnding: false,
    actionError: null,
    ...overrides,
  };
}

function renderView(active: ActiveTakeover | null, controller: Parameters<typeof aTakeoverController>[0] = {}) {
  const takeover = aTakeoverController({ state: { ...initialTakeoverState, active }, ...controller });
  const onDismiss = vi.fn();
  render(<TakeoverView takeover={takeover} onDismiss={onDismiss} />);
  return { takeover, onDismiss };
}

describe("takeover view", () => {
  it("renders nothing without a takeover", () => {
    renderView(null);

    expect(screen.queryByRole("region", { name: "Live takeover" })).not.toBeInTheDocument();
  });

  it("names the customer and shows the call as live", () => {
    renderView(anActiveTakeover());

    expect(screen.getByRole("heading", { name: "Live call with Aarav Mehta", level: 2 })).toBeInTheDocument();
    expect(screen.getByText("LIVE")).toBeInTheDocument();
  });

  it("offers an undo toast with the countdown while the call is live", () => {
    renderView(anActiveTakeover());

    expect(screen.getByRole("group", { name: "Takeover confirmation" })).toHaveTextContent("Undo available for");
  });

  it("calls undo when the supervisor presses Undo", async () => {
    const undo = vi.fn();
    renderView(anActiveTakeover(), { undo });

    await userEvent.click(screen.getByRole("button", { name: "Undo" }));

    expect(undo).toHaveBeenCalledTimes(1);
  });

  it("shows no undo toast once the undo window has passed", () => {
    renderView(anActiveTakeover({ undoDeadlineMs: Date.now() - 1 }));

    expect(screen.queryByRole("group", { name: "Takeover confirmation" })).not.toBeInTheDocument();
  });

  it("shows no undo toast while the audio is still connecting", () => {
    renderView(anActiveTakeover({ stage: "connecting" }));

    expect(screen.queryByRole("group", { name: "Takeover confirmation" })).not.toBeInTheDocument();
    expect(screen.getByText("Connecting call audio…")).toBeInTheDocument();
  });

  it("shows no undo toast after the call has ended", () => {
    renderView(anActiveTakeover({ stage: "ended", endReason: "supervisor_ended" }));

    expect(screen.queryByRole("group", { name: "Takeover confirmation" })).not.toBeInTheDocument();
  });

  it("reminds the supervisor to tell the caller the call is recorded after a consent refusal", () => {
    renderView(anActiveTakeover({ recordingReminder: true }));

    expect(screen.getByText("This call is recorded. Tell the caller.")).toBeInTheDocument();
  });

  it("shows no recording reminder when the caller agreed to recording", () => {
    renderView(anActiveTakeover({ recordingReminder: false }));

    expect(screen.queryByText(/This call is recorded/)).not.toBeInTheDocument();
  });

  it("tells a supervisor with a microphone that they can hear and be heard", () => {
    renderView(anActiveTakeover({ usesMicrophone: true }));

    expect(screen.getByText("Microphone live. You can hear the caller and they can hear you.")).toBeInTheDocument();
    expect(screen.queryByLabelText(/Say as the supervisor/)).not.toBeInTheDocument();
  });

  it("offers typing instead of speaking in test mode and sends what is typed", async () => {
    const sendFakeUtterance = vi.fn();
    renderView(anActiveTakeover({ usesMicrophone: false }), { sendFakeUtterance });

    await userEvent.type(screen.getByLabelText("Say as the supervisor (test mode, no microphone)"), "Hello Aarav");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(sendFakeUtterance).toHaveBeenCalledWith("Hello Aarav");
  });

  it("does not offer typing before the call is live", () => {
    renderView(anActiveTakeover({ usesMicrophone: false, stage: "connecting" }));

    expect(screen.queryByLabelText(/Say as the supervisor/)).not.toBeInTheDocument();
  });

  it("shows the transcript with supervisor turns labelled Supervisor", () => {
    transcript = [
      { speaker: "customer", text: "I lost my card" },
      { speaker: "supervisor", text: "I can help with that" },
    ];
    renderView(anActiveTakeover());

    const lines = screen.getByRole("heading", { name: "Live transcript" }).parentElement!;
    expect(lines).toHaveTextContent("Supervisor");
    expect(lines).toHaveTextContent("I can help with that");
    transcript = [];
  });

  it("says the conversation will appear here while there is no transcript yet", () => {
    transcript = [];
    renderView(anActiveTakeover());

    expect(screen.getByText("The conversation appears here as it happens.")).toBeInTheDocument();
  });

  it("ends the call when the supervisor presses End call", async () => {
    const endCall = vi.fn();
    renderView(anActiveTakeover(), { endCall });

    await userEvent.click(screen.getByRole("button", { name: "End call" }));

    expect(endCall).toHaveBeenCalledTimes(1);
  });

  it("cannot end the call before the audio is connected", () => {
    renderView(anActiveTakeover({ stage: "connecting" }));

    expect(screen.getByRole("button", { name: "End call" })).toBeDisabled();
  });

  it("cannot press End call again while it is ending", () => {
    renderView(anActiveTakeover({ isEnding: true }));

    expect(screen.getByRole("button", { name: "End call" })).toBeDisabled();
  });

  it("shows why an action failed as an alert", () => {
    renderView(anActiveTakeover({ actionError: "Couldn't end the call. Try again." }));

    expect(screen.getByRole("alert")).toHaveTextContent("Couldn't end the call. Try again.");
  });

  it("moves focus to the heading when the call goes live", () => {
    renderView(anActiveTakeover({ stage: "live" }));

    expect(screen.getByRole("heading", { name: /Live call with/ })).toHaveFocus();
  });

  it("does not move focus while still connecting", () => {
    renderView(anActiveTakeover({ stage: "connecting" }));

    expect(screen.getByRole("heading", { name: /Live call with/ })).not.toHaveFocus();
  });
});

describe("takeover view when the undo window runs out", () => {
  afterEach(() => vi.useRealTimers());

  async function letTheUndoWindowPass() {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(8_000);
    });
  }

  it("moves focus to the heading when the Undo button had focus as the toast disappears", async () => {
    vi.useFakeTimers();
    renderView(anActiveTakeover());
    act(() => screen.getByRole("button", { name: "Undo" }).focus());

    await letTheUndoWindowPass();

    expect(screen.queryByRole("button", { name: "Undo" })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Live call with/ })).toHaveFocus();
  });

  it("does not take focus from the End call button when the toast disappears", async () => {
    vi.useFakeTimers();
    renderView(anActiveTakeover());
    act(() => screen.getByRole("button", { name: "End call" }).focus());

    await letTheUndoWindowPass();

    expect(screen.getByRole("button", { name: "End call" })).toHaveFocus();
  });
});

describe("takeover view after the call ended", () => {
  const ended = (overrides: Partial<ActiveTakeover>) =>
    anActiveTakeover({ stage: "ended", ...overrides });

  it("shows a Caller disconnected banner when the caller hung up", () => {
    renderView(ended({ endReason: "caller_disconnected" }));

    expect(screen.getByText("Caller disconnected")).toBeInTheDocument();
  });

  it("shows the call as Completed with the heading naming the customer", () => {
    renderView(ended({ endReason: "caller_disconnected" }));

    expect(screen.getByRole("heading", { name: "Call ended with Aarav Mehta" })).toBeInTheDocument();
    expect(screen.getByText("Completed")).toBeInTheDocument();
  });

  it("moves focus to the heading so the supervisor learns the call ended", () => {
    renderView(ended({ endReason: "caller_disconnected" }));

    expect(screen.getByRole("heading", { name: /Call ended with/ })).toHaveFocus();
  });

  it("says the escalation is resolved when the supervisor ended the call", () => {
    renderView(ended({ endReason: "supervisor_ended" }));

    expect(screen.getByText("The call is complete and the escalation is resolved.")).toBeInTheDocument();
    expect(screen.queryByText("Caller disconnected")).not.toBeInTheDocument();
  });

  it("says the audio connection was lost when the supervisor's socket dropped", () => {
    renderView(ended({ endReason: "connection_lost" }));

    expect(screen.getByText("The audio connection was lost, so the call ended.")).toBeInTheDocument();
  });

  it("moves focus to the heading when a live call ends after the supervisor pressed End call", async () => {
    const takeover = aTakeoverController({ state: { ...initialTakeoverState, active: anActiveTakeover() } });
    const view = render(<TakeoverView takeover={takeover} onDismiss={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "End call" }));

    const endedState = { ...initialTakeoverState, active: ended({ endReason: "supervisor_ended" }) };
    view.rerender(<TakeoverView takeover={aTakeoverController({ state: endedState })} onDismiss={() => {}} />);

    expect(screen.getByRole("heading", { name: /Call ended with/ })).toHaveFocus();
  });

  it("offers a way back to the escalations", async () => {
    const { onDismiss } = renderView(ended({ endReason: "supervisor_ended" }));

    await userEvent.click(screen.getByRole("button", { name: "Back to escalations" }));

    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("no longer offers End call", () => {
    renderView(ended({ endReason: "supervisor_ended" }));

    expect(screen.queryByRole("button", { name: "End call" })).not.toBeInTheDocument();
  });
});
