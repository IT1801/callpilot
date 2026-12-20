import { describe, expect, it } from "vitest";
import {
  initialTakeoverState,
  isTakeoverInProgress,
  takeoverReducer,
  type AcceptedTakeover,
  type EndReason,
  type TakeoverAction,
  type TakeoverState,
} from "./takeover-state";

const ACCEPTED: AcceptedTakeover = {
  escalationId: "esc-1",
  callId: "call-1",
  customerName: "Aarav Mehta",
  recordingReminder: false,
  usesMicrophone: true,
  startedAtMs: 1_000,
  undoDeadlineMs: 9_000,
};

function run(...actions: TakeoverAction[]): TakeoverState {
  return actions.reduce(takeoverReducer, initialTakeoverState);
}

const accepted = (overrides: Partial<AcceptedTakeover> = {}): TakeoverAction => ({
  type: "accepted",
  takeover: { ...ACCEPTED, ...overrides },
});

describe("takeover state: starting", () => {
  it("remembers which escalation is being started", () => {
    expect(run({ type: "begin", escalationId: "esc-1" }).startingEscalationId).toBe("esc-1");
  });

  it("forgets an earlier failure and return when a new start begins", () => {
    const state = run(
      { type: "startFailed", escalationId: "esc-1", message: "nope" },
      { type: "begin", escalationId: "esc-2" },
    );

    expect(state.startFailure).toBeNull();
    expect(state.returnedEscalationId).toBeNull();
  });

  it("records why a start failed and stops showing it as starting", () => {
    const state = run(
      { type: "begin", escalationId: "esc-1" },
      { type: "startFailed", escalationId: "esc-1", message: "Microphone blocked" },
    );

    expect(state.startingEscalationId).toBeNull();
    expect(state.startFailure).toEqual({ escalationId: "esc-1", message: "Microphone blocked" });
    expect(state.active).toBeNull();
  });

  it("starts the takeover in the connecting stage once the server accepts", () => {
    const state = run({ type: "begin", escalationId: "esc-1" }, accepted());

    expect(state.startingEscalationId).toBeNull();
    expect(state.active).toMatchObject({
      escalationId: "esc-1",
      customerName: "Aarav Mehta",
      stage: "connecting",
      endReason: null,
      isEnding: false,
      actionError: null,
      undoDeadlineMs: 9_000,
    });
  });

  it("keeps a takeover in progress when another start begins", () => {
    const state = run(accepted(), { type: "begin", escalationId: "esc-2" });

    expect(state.active?.escalationId).toBe("esc-1");
  });

  it("drops a finished takeover when a new start begins", () => {
    const state = run(accepted(), { type: "connected" }, { type: "ended", reason: "supervisor_ended" }, {
      type: "begin",
      escalationId: "esc-2",
    });

    expect(state.active).toBeNull();
  });
});

describe("takeover state: going live", () => {
  it("goes live and announces it once the audio connects", () => {
    const state = run(accepted(), { type: "connected" });

    expect(state.active?.stage).toBe("live");
    expect(state.announcement?.text).toBe(
      "Takeover started with Aarav Mehta. You are now connected to the caller. Undo available for 8 seconds.",
    );
  });

  it("announces the undo window the server gave, not a fixed eight seconds", () => {
    const state = run(accepted({ startedAtMs: 2_000, undoDeadlineMs: 17_000 }), { type: "connected" });

    expect(state.announcement?.text).toContain("Undo available for 15 seconds.");
  });

  it("ignores a connected message when there is no takeover", () => {
    expect(run({ type: "connected" })).toEqual(initialTakeoverState);
  });

  it("does not announce twice when connected arrives again", () => {
    const live = run(accepted(), { type: "connected" });

    expect(takeoverReducer(live, { type: "connected" })).toBe(live);
  });

  it("gives every announcement a new id so a repeated text is read out again", () => {
    const first = run(accepted(), { type: "connected" });
    const second = takeoverReducer(first, { type: "ended", reason: "supervisor_ended" });

    expect(second.announcement!.id).toBeGreaterThan(first.announcement!.id);
  });
});

describe("takeover state: ending the call", () => {
  it.each<[EndReason, string]>([
    ["supervisor_ended", "Call ended. The escalation is resolved."],
    ["supervisor_left", "Call ended."],
    ["caller_disconnected", "Caller disconnected. The call has ended."],
    ["connection_lost", "Call audio connection was lost. The call has ended."],
  ])("marks the call ended and announces it when the reason is %s", (reason, announcement) => {
    const state = run(accepted(), { type: "connected" }, { type: "ending" }, { type: "ended", reason });

    expect(state.active).toMatchObject({ stage: "ended", endReason: reason, isEnding: false });
    expect(state.announcement?.text).toBe(announcement);
  });

  it("keeps the first reason when the call ends twice", () => {
    const state = run(
      accepted(),
      { type: "connected" },
      { type: "ended", reason: "caller_disconnected" },
      { type: "ended", reason: "connection_lost" },
    );

    expect(state.active?.endReason).toBe("caller_disconnected");
  });

  it("ignores an end when there is no takeover", () => {
    expect(run({ type: "ended", reason: "supervisor_ended" })).toEqual(initialTakeoverState);
  });

  it("shows the takeover as ending while the end-call request is out", () => {
    expect(run(accepted(), { type: "connected" }, { type: "ending" }).active?.isEnding).toBe(true);
  });

  it("shows why an action failed and lets the supervisor try again", () => {
    const state = run(
      accepted(),
      { type: "connected" },
      { type: "ending" },
      { type: "actionFailed", message: "Couldn't end the call. Try again." },
    );

    expect(state.active).toMatchObject({ isEnding: false, actionError: "Couldn't end the call. Try again." });
  });

  it("clears an earlier action error when the supervisor tries again", () => {
    const state = run(accepted(), { type: "actionFailed", message: "x" }, { type: "ending" });

    expect(state.active?.actionError).toBeNull();
  });

  it("clears a finished takeover when it is dismissed", () => {
    const state = run(accepted(), { type: "ended", reason: "supervisor_ended" }, { type: "dismissed" });

    expect(state.active).toBeNull();
  });
});

describe("takeover state: undo and failed connections", () => {
  it("returns to the inbox on release and says so", () => {
    const state = run(accepted(), { type: "released" });

    expect(state.active).toBeNull();
    expect(state.returnedEscalationId).toBe("esc-1");
    expect(state.announcement?.text).toBe("Takeover undone. The escalation is back in the inbox.");
  });

  it("ignores a release after the call already ended", () => {
    const ended = run(accepted(), { type: "ended", reason: "caller_disconnected" });

    expect(takeoverReducer(ended, { type: "released" })).toBe(ended);
  });

  it("returns to the inbox with the reason when the audio never connects", () => {
    const state = run(accepted(), { type: "connectionFailed", message: "Couldn't connect" });

    expect(state.active).toBeNull();
    expect(state.returnedEscalationId).toBe("esc-1");
    expect(state.startFailure).toEqual({ escalationId: "esc-1", message: "Couldn't connect" });
  });
});

describe("isTakeoverInProgress", () => {
  it("is false with no takeover", () => {
    expect(isTakeoverInProgress(initialTakeoverState)).toBe(false);
  });

  it.each(["connecting", "live"] as const)("is true while %s", (stage) => {
    const state = stage === "live" ? run(accepted(), { type: "connected" }) : run(accepted());

    expect(isTakeoverInProgress(state)).toBe(true);
  });

  it("is false once the call has ended, so another can be accepted", () => {
    expect(isTakeoverInProgress(run(accepted(), { type: "ended", reason: "supervisor_ended" }))).toBe(false);
  });
});
