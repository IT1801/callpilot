import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import type { EscalationOutcome, TakeoverStarted } from "@/lib/api-schemas";
import { anEscalationDetail } from "@/features/escalations/escalation-fixtures";
import type { SupervisorCallListeners } from "./supervisor-call-client";
import { AUDIO_CONNECTION_FAILED_MESSAGE, MICROPHONE_DENIED_MESSAGE } from "./takeover-failures";
import { useTakeover } from "./use-takeover";

const apiGet = vi.fn();
const acceptEscalation = vi.fn();
const undoTakeover = vi.fn();
const endTakeoverCall = vi.fn();
const prepareSupervisorAudio = vi.fn();
const callOrder: string[] = [];

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: (...args: unknown[]) => apiGet(...args),
}));
vi.mock("@/lib/config", () => ({ getCallSocketBaseUrl: () => "ws://backend" }));
vi.mock("./takeover-api", () => ({
  acceptEscalation: (...args: unknown[]) => acceptEscalation(...args),
  undoTakeover: (...args: unknown[]) => undoTakeover(...args),
  endTakeoverCall: (...args: unknown[]) => endTakeoverCall(...args),
}));
vi.mock("./supervisor-call-client", () => ({
  prepareSupervisorAudio: (...args: unknown[]) => prepareSupervisorAudio(...args),
}));

const NOW = 1_000_000;

function aStartedTakeover(overrides: Partial<TakeoverStarted> = {}): TakeoverStarted {
  return {
    escalation: anEscalationDetail({ id: "esc-1", callId: "call-1", customerName: "Aarav Mehta" }),
    audioTicket: "ticket value/1",
    undoSeconds: 8,
    recordingReminder: false,
    ...overrides,
  };
}

const anOutcome = (): EscalationOutcome => ({ escalation: anEscalationDetail() });
const refusal = (code: string, extra: Record<string, unknown> = {}) =>
  new ApiError(409, "Conflict", { code, message: "x", takenOverBy: null, ...extra });

let audio: { connect: ReturnType<typeof vi.fn>; release: ReturnType<typeof vi.fn> };
let call: { close: ReturnType<typeof vi.fn>; sendFakeUtterance: ReturnType<typeof vi.fn> };
let listeners: SupervisorCallListeners;

beforeEach(() => {
  vi.spyOn(Date, "now").mockReturnValue(NOW);
  for (const mock of [apiGet, acceptEscalation, undoTakeover, endTakeoverCall, prepareSupervisorAudio]) mock.mockReset();
  callOrder.length = 0;
  call = { close: vi.fn(), sendFakeUtterance: vi.fn() };
  audio = {
    connect: vi.fn(async (_url: string, _create: unknown, given: SupervisorCallListeners) => {
      listeners = given;
      return call;
    }),
    release: vi.fn(),
  };
  apiGet.mockResolvedValue({ fakeProviders: false });
  prepareSupervisorAudio.mockImplementation(async () => {
    callOrder.push("microphone");
    return audio;
  });
  acceptEscalation.mockImplementation(async () => {
    callOrder.push("accept");
    return aStartedTakeover();
  });
  undoTakeover.mockResolvedValue(anOutcome());
  endTakeoverCall.mockResolvedValue(anOutcome());
});

afterEach(() => {
  vi.restoreAllMocks();
});

async function startedTakeover() {
  const view = renderHook(() => useTakeover());
  await act(() => view.result.current.start("esc-1"));
  return view;
}

async function liveTakeover() {
  const view = await startedTakeover();
  act(() => listeners.onConnected());
  return view;
}

describe("starting a takeover", () => {
  it("asks for the microphone before it tells the server to accept", async () => {
    await startedTakeover();

    expect(callOrder).toEqual(["microphone", "accept"]);
  });

  it("asks for the microphone with a real microphone when the providers are real", async () => {
    await startedTakeover();

    expect(prepareSupervisorAudio.mock.calls[0][0].startMicrophone).toBeTypeOf("function");
  });

  it("uses no microphone in test mode with fake providers", async () => {
    apiGet.mockResolvedValue({ fakeProviders: true });

    const view = await startedTakeover();

    expect(prepareSupervisorAudio.mock.calls[0][0].startMicrophone).toBeNull();
    expect(view.result.current.state.active?.usesMicrophone).toBe(false);
  });

  it("assumes a microphone is needed when the demo config cannot be read", async () => {
    apiGet.mockRejectedValue(new Error("offline"));

    const view = await startedTakeover();

    expect(view.result.current.state.active?.usesMicrophone).toBe(true);
  });

  it("does not accept at all when the microphone is denied", async () => {
    prepareSupervisorAudio.mockRejectedValue(new DOMException("denied", "NotAllowedError"));
    const view = renderHook(() => useTakeover());

    await act(() => view.result.current.start("esc-1"));

    expect(acceptEscalation).not.toHaveBeenCalled();
    expect(view.result.current.state.active).toBeNull();
    expect(view.result.current.state.startFailure).toEqual({
      escalationId: "esc-1",
      message: MICROPHONE_DENIED_MESSAGE,
    });
    expect(view.result.current.state.startingEscalationId).toBeNull();
    expect(view.result.current.state.startFailure?.message).toMatch(/blocked[\s\S]*escalation is still in the inbox/);
  });

  it("gives the microphone back and shows who has the call when another supervisor accepted first", async () => {
    acceptEscalation.mockRejectedValue(refusal("already_taken_over", { takenOverBy: "Meera Iyer" }));
    const view = renderHook(() => useTakeover());

    await act(() => view.result.current.start("esc-1"));

    expect(audio.release).toHaveBeenCalled();
    expect(view.result.current.state.active).toBeNull();
    expect(view.result.current.state.startFailure?.message).toBe("Already taken over by Meera Iyer");
  });

  it("shows the generic message when accepting fails for an unknown reason", async () => {
    acceptEscalation.mockRejectedValue(new Error("network"));
    const view = renderHook(() => useTakeover());

    await act(() => view.result.current.start("esc-1"));

    expect(view.result.current.state.startFailure?.message).toBe("Couldn't take over the call. Try again.");
    expect(audio.release).toHaveBeenCalled();
  });

  it("connects the call audio with the ticket from the server", async () => {
    await startedTakeover();

    expect(audio.connect.mock.calls[0][0]).toBe("ws://backend/ws/supervisor-call?ticket=ticket%20value%2F1");
  });

  it("starts in the connecting stage with the undo deadline taken from the server", async () => {
    const view = await startedTakeover();

    expect(view.result.current.state.active).toMatchObject({
      escalationId: "esc-1",
      callId: "call-1",
      customerName: "Aarav Mehta",
      stage: "connecting",
      undoDeadlineMs: NOW + 8_000,
    });
  });

  it("carries the recording reminder from the server", async () => {
    acceptEscalation.mockResolvedValue(aStartedTakeover({ recordingReminder: true }));

    const view = await startedTakeover();

    expect(view.result.current.state.active?.recordingReminder).toBe(true);
  });

  it("goes live and announces it when the call audio is connected", async () => {
    const view = await liveTakeover();

    expect(view.result.current.state.active?.stage).toBe("live");
    expect(view.result.current.state.announcement?.text).toContain("Takeover started with Aarav Mehta");
  });

  it("cancels the takeover and tells the server when the call audio cannot connect", async () => {
    audio.connect.mockRejectedValue(new Error("no socket"));
    const view = renderHook(() => useTakeover());

    await act(() => view.result.current.start("esc-1"));

    expect(undoTakeover).toHaveBeenCalledWith("esc-1");
    expect(view.result.current.state.active).toBeNull();
    expect(view.result.current.state.startFailure?.message).toBe(AUDIO_CONNECTION_FAILED_MESSAGE);
    expect(view.result.current.state.returnedEscalationId).toBe("esc-1");
  });
});

describe("undoing a takeover", () => {
  it("tells the server, closes the call audio and returns to the inbox", async () => {
    const view = await liveTakeover();

    await act(() => view.result.current.undo());

    expect(undoTakeover).toHaveBeenCalledWith("esc-1");
    expect(call.close).toHaveBeenCalled();
    expect(audio.release).toHaveBeenCalled();
    expect(view.result.current.state.active).toBeNull();
    expect(view.result.current.state.returnedEscalationId).toBe("esc-1");
  });

  it("keeps the takeover and says why when the undo window has closed", async () => {
    undoTakeover.mockRejectedValue(refusal("undo_window_closed"));
    const view = await liveTakeover();

    await act(() => view.result.current.undo());

    expect(view.result.current.state.active?.actionError).toBe("The undo window has closed.");
    expect(view.result.current.state.active?.stage).toBe("live");
    expect(call.close).not.toHaveBeenCalled();
  });

  it("treats a caller who already left as the call ending", async () => {
    undoTakeover.mockRejectedValue(refusal("caller_left"));
    const view = await liveTakeover();

    await act(() => view.result.current.undo());

    expect(view.result.current.state.active).toMatchObject({ stage: "ended", endReason: "caller_disconnected" });
  });

  it("does nothing when there is no takeover", async () => {
    const view = renderHook(() => useTakeover());

    await act(() => view.result.current.undo());

    expect(undoTakeover).not.toHaveBeenCalled();
  });

  it("returns to the inbox when the server releases the takeover by itself", async () => {
    const view = await startedTakeover();

    act(() => listeners.onReleased());

    expect(view.result.current.state.active).toBeNull();
    expect(call.close).toHaveBeenCalled();
  });
});

describe("ending the call", () => {
  it("asks the server to end it and shows the call as ended by the supervisor", async () => {
    const view = await liveTakeover();

    await act(() => view.result.current.endCall());

    expect(endTakeoverCall).toHaveBeenCalledWith("esc-1");
    expect(view.result.current.state.active).toMatchObject({ stage: "ended", endReason: "supervisor_ended" });
    expect(audio.release).toHaveBeenCalled();
  });

  it("says why when ending the call fails and lets them try again", async () => {
    endTakeoverCall.mockRejectedValue(new Error("network"));
    const view = await liveTakeover();

    await act(() => view.result.current.endCall());

    expect(view.result.current.state.active).toMatchObject({
      stage: "live",
      isEnding: false,
      actionError: "Couldn't end the call. Try again.",
    });
  });

  it("shows Caller disconnected when the call already ended on the caller's side", async () => {
    endTakeoverCall.mockRejectedValue(refusal("caller_left"));
    const view = await liveTakeover();

    await act(() => view.result.current.endCall());

    expect(view.result.current.state.active?.endReason).toBe("caller_disconnected");
  });

  it.each(["supervisor_ended", "caller_disconnected", "supervisor_left"] as const)(
    "shows the call as ended when the server reports %s",
    async (cause) => {
      const view = await liveTakeover();

      act(() => listeners.onCallEnded(cause));

      expect(view.result.current.state.active).toMatchObject({ stage: "ended", endReason: cause });
      expect(call.close).toHaveBeenCalled();
    },
  );

  it("treats a dropped audio connection as the call ending", async () => {
    const view = await liveTakeover();

    act(() => listeners.onDropped());

    expect(view.result.current.state.active).toMatchObject({ stage: "ended", endReason: "connection_lost" });
  });

  it("clears a finished takeover when dismissed", async () => {
    const view = await liveTakeover();
    act(() => listeners.onCallEnded("supervisor_ended"));

    act(() => view.result.current.dismiss());

    expect(view.result.current.state.active).toBeNull();
  });
});

describe("while the supervisor is on the call", () => {
  it("passes what the supervisor types in test mode to the call", async () => {
    const view = await liveTakeover();

    view.result.current.sendFakeUtterance("Hello Aarav");

    expect(call.sendFakeUtterance).toHaveBeenCalledWith("Hello Aarav");
  });

  it("refreshes the transcript when a turn is added to the call being taken over", async () => {
    const view = await liveTakeover();
    const before = view.result.current.transcriptVersion;

    act(() => view.result.current.handleServerEvent({ type: "turn.added", callId: "call-1" }));

    expect(view.result.current.transcriptVersion).toBe(before + 1);
  });

  it("refreshes the transcript when the call updates", async () => {
    const view = await liveTakeover();
    const before = view.result.current.transcriptVersion;

    act(() => view.result.current.handleServerEvent({ type: "call.updated", callId: "call-1" }));

    expect(view.result.current.transcriptVersion).toBe(before + 1);
  });

  it("ignores turns on other calls", async () => {
    const view = await liveTakeover();
    const before = view.result.current.transcriptVersion;

    act(() => view.result.current.handleServerEvent({ type: "turn.added", callId: "call-other" }));

    expect(view.result.current.transcriptVersion).toBe(before);
  });

  it("ignores events that do not change the transcript", async () => {
    const view = await liveTakeover();
    const before = view.result.current.transcriptVersion;

    act(() => view.result.current.handleServerEvent({ type: "escalation.updated", callId: "call-1" }));

    expect(view.result.current.transcriptVersion).toBe(before);
  });

  it("warns before the page is closed during a takeover, and stops warning when it ends", async () => {
    const view = await liveTakeover();
    const leaving = () => {
      const event = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(event);
      return event.defaultPrevented;
    };
    expect(leaving()).toBe(true);

    act(() => listeners.onCallEnded("supervisor_ended"));

    await waitFor(() => expect(leaving()).toBe(false));
    view.unmount();
  });

  it("hangs up the live call when the supervisor navigates away", async () => {
    const view = await liveTakeover();

    view.unmount();

    expect(endTakeoverCall).toHaveBeenCalledWith("esc-1");
    await waitFor(() => expect(audio.release).toHaveBeenCalled());
  });

  it("does not hang up a call that is not live when the screen is left", async () => {
    const view = await startedTakeover();

    view.unmount();

    expect(endTakeoverCall).not.toHaveBeenCalled();
    expect(audio.release).toHaveBeenCalled();
  });
});
