import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { connectCall, type CallDependencies, type CallHandle } from "@/features/call/call-client";
import { ApiError, apiPost } from "@/lib/api";
import { FakeEventSource, installFakeEventSource } from "@/test/fake-event-source";
import { useSoftphone } from "./use-softphone";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiPost: vi.fn(),
}));
vi.mock("@/features/call/call-client", () => ({ connectCall: vi.fn() }));

const CALLER = "Nova Bank";
const DECLINE_FAILED = "Couldn't decline the call. Try again.";

let deps: CallDependencies;
let handle: { [K in keyof CallHandle]: ReturnType<typeof vi.fn> };

const stream = () => FakeEventSource.instances.at(-1) as FakeEventSource;
const ringWith = (ticket = "ticket-1") => stream().emit("ringing", { ticket, caller: CALLER });

function renderSoftphone(customerId: string | null = "cust-aarav") {
  return renderHook(({ id }) => useSoftphone({ customerId: id, usesMicrophone: false }), {
    initialProps: { id: customerId },
  });
}

async function answeredCall() {
  const hook = renderSoftphone();
  ringWith();
  await act(async () => hook.result.current.answer());
  return hook;
}

const serverClosesTheCall = () => act(() => deps.onClosed());

describe("useSoftphone", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    installFakeEventSource();
    vi.mocked(apiPost).mockResolvedValue(undefined);
    handle = { hangUp: vi.fn(), sendFakeUtterance: vi.fn(), sendDtmf: vi.fn() };
    vi.mocked(connectCall).mockImplementation(async (given) => {
      deps = given;
      return handle as unknown as CallHandle;
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  describe("waiting", () => {
    it("waits for calls before anyone rings", () => {
      const { result } = renderSoftphone();

      expect(result.current.view).toBe("waiting");
      expect(result.current.ring).toBeNull();
    });

    it("waits for calls when no phone owner is chosen", () => {
      const { result } = renderSoftphone(null);

      expect(result.current.view).toBe("waiting");
      expect(result.current.isListening).toBe(false);
    });

    it("reports when it is listening for rings", () => {
      const { result } = renderSoftphone();

      stream().open();

      expect(result.current.isListening).toBe(true);
    });
  });

  describe("ringing", () => {
    it("shows the incoming call, with the caller, when the phone rings", () => {
      const { result } = renderSoftphone();

      ringWith();

      expect(result.current.view).toBe("incoming");
      expect(result.current.ring?.caller).toBe(CALLER);
    });

    it("goes back to waiting when the ring ends before it is answered", () => {
      const { result } = renderSoftphone();
      ringWith();

      stream().emit("ring_ended");

      expect(result.current.view).toBe("waiting");
    });
  });

  describe("answering", () => {
    it("opens the softphone socket with the ring's ticket", async () => {
      await answeredCall();

      expect(connectCall).toHaveBeenCalledTimes(1);
      expect(deps.socketUrl).toMatch(/\/ws\/softphone\?ticket=ticket-1$/);
    });

    it("encodes the ticket in the socket address", async () => {
      const hook = renderSoftphone();
      ringWith("a b&c");

      await act(async () => hook.result.current.answer());

      expect(deps.socketUrl).toMatch(/\/ws\/softphone\?ticket=a%20b%26c$/);
    });

    it("shows the call, and no longer the incoming screen, once answered", async () => {
      const { result } = await answeredCall();

      expect(result.current.view).toBe("call");
      expect(result.current.isInCall).toBe(true);
      expect(result.current.ring).toBeNull();
    });

    it("does nothing when there is no ring to answer", async () => {
      const { result } = renderSoftphone();

      await act(async () => result.current.answer());

      expect(connectCall).not.toHaveBeenCalled();
      expect(result.current.view).toBe("waiting");
    });

    it("keeps showing the call after the server ends it, so the borrower sees it ended", async () => {
      const { result } = await answeredCall();

      serverClosesTheCall();

      expect(result.current.call.phase).toBe("ended");
      expect(result.current.view).toBe("call");
      expect(result.current.isInCall).toBe(false);
    });

    it("goes back to waiting once the borrower is done with the ended call", async () => {
      const { result } = await answeredCall();
      serverClosesTheCall();

      act(() => result.current.leaveCall());

      expect(result.current.view).toBe("waiting");
    });

    it("shows the next call when the phone rings again after Done, and answers it", async () => {
      const { result } = await answeredCall();
      serverClosesTheCall();
      act(() => result.current.leaveCall());

      ringWith("ticket-2");
      expect(result.current.view).toBe("incoming");
      await act(async () => result.current.answer());

      expect(result.current.view).toBe("call");
      expect(deps.socketUrl).toMatch(/ticket=ticket-2$/);
    });
  });

  describe("a second call after Done", () => {
    it("shows the second call ending too, until Done is pressed again", async () => {
      const { result } = await answeredCall();
      serverClosesTheCall();
      act(() => result.current.leaveCall());
      ringWith("ticket-2");
      await act(async () => result.current.answer());

      serverClosesTheCall();

      expect(result.current.call.phase).toBe("ended");
      expect(result.current.view).toBe("call");
    });
  });

  describe("a ring ending during a call", () => {
    it("never interrupts a call in progress", async () => {
      const { result } = await answeredCall();

      stream().emit("ring_ended");

      expect(result.current.view).toBe("call");
      expect(result.current.call.phase).toBe("live");
      expect(handle.hangUp).not.toHaveBeenCalled();
    });

    it("never interrupts a call that is still connecting", async () => {
      const { result } = renderSoftphone();
      ringWith();
      vi.mocked(connectCall).mockReturnValue(new Promise(() => {}));

      act(() => void result.current.answer());
      stream().emit("ring_ended");

      expect(result.current.call.phase).toBe("connecting");
      expect(result.current.view).toBe("call");
    });

    it("keeps showing the call when another ring arrives during it", async () => {
      const { result } = await answeredCall();

      ringWith("ticket-2");

      expect(result.current.view).toBe("call");
      expect(result.current.call.phase).toBe("live");
    });

    it("keeps the ended call on screen when a ring ends after the call", async () => {
      const { result } = await answeredCall();
      serverClosesTheCall();

      stream().emit("ring_ended");

      expect(result.current.view).toBe("call");
    });
  });

  describe("declining", () => {
    it("tells the server which ticket was declined and stops ringing", async () => {
      const { result } = renderSoftphone();
      ringWith("ticket-7");

      await act(async () => result.current.decline());

      expect(apiPost).toHaveBeenCalledWith("/softphone/decline", { ticket: "ticket-7" });
      expect(result.current.view).toBe("waiting");
      expect(result.current.declineError).toBeNull();
    });

    it("never opens a call when declining", async () => {
      const { result } = renderSoftphone();
      ringWith();

      await act(async () => result.current.decline());

      expect(connectCall).not.toHaveBeenCalled();
    });

    it("keeps ringing, with a message, when the server can't be told", async () => {
      vi.mocked(apiPost).mockRejectedValue(new ApiError(500, "Server Error"));
      const { result } = renderSoftphone();
      ringWith();

      await act(async () => result.current.decline());

      expect(result.current.view).toBe("incoming");
      expect(result.current.declineError).toBe(DECLINE_FAILED);
    });

    it("keeps ringing, with a message, when the request itself fails", async () => {
      vi.mocked(apiPost).mockRejectedValue(new TypeError("Failed to fetch"));
      const { result } = renderSoftphone();
      ringWith();

      await act(async () => result.current.decline());

      expect(result.current.declineError).toBe(DECLINE_FAILED);
    });

    it("can still be answered after a failed decline", async () => {
      vi.mocked(apiPost).mockRejectedValue(new ApiError(500, "Server Error"));
      const { result } = renderSoftphone();
      ringWith();
      await act(async () => result.current.decline());

      await act(async () => result.current.answer());

      expect(result.current.view).toBe("call");
    });

    it("clears the message once a retry succeeds", async () => {
      vi.mocked(apiPost).mockRejectedValueOnce(new ApiError(500, "Server Error")).mockResolvedValueOnce(undefined);
      const { result } = renderSoftphone();
      ringWith();
      await act(async () => result.current.decline());

      await act(async () => result.current.decline());

      expect(result.current.declineError).toBeNull();
      expect(result.current.view).toBe("waiting");
    });

    it("does not show an old decline failure on the next ring", async () => {
      vi.mocked(apiPost).mockRejectedValue(new ApiError(500, "Server Error"));
      const { result } = renderSoftphone();
      ringWith("ticket-1");
      await act(async () => result.current.decline());
      stream().emit("ring_ended");

      ringWith("ticket-2");

      expect(result.current.declineError).toBeNull();
    });

    it("does nothing when there is no ring to decline", async () => {
      const { result } = renderSoftphone();

      await act(async () => result.current.decline());

      expect(apiPost).not.toHaveBeenCalled();
    });
  });
});
