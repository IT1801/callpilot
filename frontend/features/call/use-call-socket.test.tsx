import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { connectCall, type CallDependencies, type CallHandle } from "./call-client";
import { useCallSocket } from "./use-call-socket";

vi.mock("./call-client", () => ({ connectCall: vi.fn() }));

const SOCKET_URL = "ws://localhost:8000/ws/test-call?ticket=t";
const COULD_NOT_START = "Couldn't start the call. Check the microphone permission and try again.";

let deps: CallDependencies;
let handle: { [K in keyof CallHandle]: ReturnType<typeof vi.fn> };

const resolvesToTheSocketUrl = () => Promise.resolve(SOCKET_URL);

async function startLiveCall(usesMicrophone = false) {
  const hook = renderHook(() => useCallSocket({ usesMicrophone }));
  await act(() => hook.result.current.connect(resolvesToTheSocketUrl));
  return hook;
}

const serverSays = (state: { tier: "T0" | "T1" | "T2"; awaitingPasscode: boolean }) => act(() => deps.onCallState(state));

describe("useCallSocket", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    handle = { hangUp: vi.fn(), sendFakeUtterance: vi.fn(), sendDtmf: vi.fn() };
    vi.mocked(connectCall).mockImplementation(async (given) => {
      deps = given;
      return handle as unknown as CallHandle;
    });
  });

  describe("connect", () => {
    it("starts idle, with nothing to show", () => {
      const { result } = renderHook(() => useCallSocket({ usesMicrophone: false }));

      expect(result.current.phase).toBe("idle");
      expect(result.current.callState).toBeNull();
      expect(result.current.errorMessage).toBeNull();
    });

    it("goes live on the socket url the resolver gives", async () => {
      const { result } = await startLiveCall();

      expect(result.current.phase).toBe("live");
      expect(deps.socketUrl).toBe(SOCKET_URL);
    });

    it("goes to the error phase, with a message, when the resolver rejects", async () => {
      const { result } = renderHook(() => useCallSocket({ usesMicrophone: false }));

      await act(() => result.current.connect(() => Promise.reject(new Error("ticket refused"))));

      expect(result.current.phase).toBe("error");
      expect(result.current.errorMessage).toBe(COULD_NOT_START);
    });

    it("never opens a call when the resolver rejects", async () => {
      const { result } = renderHook(() => useCallSocket({ usesMicrophone: false }));

      await act(() => result.current.connect(() => Promise.reject(new Error("ticket refused"))));

      expect(connectCall).not.toHaveBeenCalled();
    });

    it("clears an earlier error when the next attempt goes through", async () => {
      const { result } = renderHook(() => useCallSocket({ usesMicrophone: false }));
      await act(() => result.current.connect(() => Promise.reject(new Error("ticket refused"))));

      await act(() => result.current.connect(resolvesToTheSocketUrl));

      expect(result.current.phase).toBe("live");
      expect(result.current.errorMessage).toBeNull();
    });

    it("goes to the error phase when the call cannot be opened", async () => {
      vi.mocked(connectCall).mockRejectedValue(new Error("microphone denied"));
      const { result } = renderHook(() => useCallSocket({ usesMicrophone: true }));

      await act(() => result.current.connect(resolvesToTheSocketUrl));

      expect(result.current.phase).toBe("error");
      expect(result.current.errorMessage).toBe(COULD_NOT_START);
    });

    it("does not start the microphone for a call that does not use it", async () => {
      await startLiveCall(false);

      expect(deps.startMicrophone).toBeNull();
    });

    it("starts the microphone for a call that uses it", async () => {
      await startLiveCall(true);

      expect(deps.startMicrophone).toBeTypeOf("function");
    });
  });

  describe("call state", () => {
    it("shows the tier and passcode state the server reports", async () => {
      const { result } = await startLiveCall();

      await serverSays({ tier: "T1", awaitingPasscode: true });

      expect(result.current.callState).toEqual({ tier: "T1", awaitingPasscode: true });
    });

    it("replaces the call state with each later update", async () => {
      const { result } = await startLiveCall();
      await serverSays({ tier: "T1", awaitingPasscode: true });

      await serverSays({ tier: "T2", awaitingPasscode: false });

      expect(result.current.callState).toEqual({ tier: "T2", awaitingPasscode: false });
    });

    it("stops awaiting the passcode, and ends the call, when the socket closes", async () => {
      const { result } = await startLiveCall();
      await serverSays({ tier: "T1", awaitingPasscode: true });

      act(() => deps.onClosed());

      expect(result.current.callState).toEqual({ tier: "T1", awaitingPasscode: false });
      expect(result.current.phase).toBe("ended");
    });
  });

  describe("keypad entry", () => {
    it("passes the digits to the call and notes they were sent", async () => {
      const { result } = await startLiveCall();

      act(() => result.current.sendDtmf("739158"));

      expect(handle.sendDtmf).toHaveBeenCalledExactlyOnceWith("739158");
      expect(result.current.hasSentDtmf).toBe(true);
    });

    it("forgets the sent code when the keypad comes back for a new code", async () => {
      const { result } = await startLiveCall();
      await serverSays({ tier: "T1", awaitingPasscode: true });
      act(() => result.current.sendDtmf("739158"));
      await serverSays({ tier: "T1", awaitingPasscode: false });
      expect(result.current.hasSentDtmf).toBe(true);

      await serverSays({ tier: "T1", awaitingPasscode: true });

      expect(result.current.hasSentDtmf).toBe(false);
    });

    it("keeps the sent code while the same wait for a code carries on", async () => {
      const { result } = await startLiveCall();
      await serverSays({ tier: "T1", awaitingPasscode: true });
      act(() => result.current.sendDtmf("739158"));

      await serverSays({ tier: "T1", awaitingPasscode: true });

      expect(result.current.hasSentDtmf).toBe(true);
    });

    it("starts a new call with no code sent", async () => {
      const { result } = await startLiveCall();
      act(() => result.current.sendDtmf("739158"));

      await act(() => result.current.connect(resolvesToTheSocketUrl));

      expect(result.current.hasSentDtmf).toBe(false);
    });
  });
});
