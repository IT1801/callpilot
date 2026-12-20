import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { liveWaitSeconds, receiveNow, waitReadout } from "./wait-clock";

describe("live wait clock", () => {
  it("shows the server's wait when no time has passed since it was received", () => {
    expect(liveWaitSeconds(134, 5_000, 5_000)).toBe(134);
  });

  it("adds the whole seconds that have passed since receipt", () => {
    expect(liveWaitSeconds(134, 5_000, 8_000)).toBe(137);
  });

  it("does not round a partial second up", () => {
    expect(liveWaitSeconds(10, 0, 2_999)).toBe(12);
  });

  it("counts from receipt, not from the browser's own idea of the wall-clock time", () => {
    const receivedLongAfterTheEpoch = 1_900_000_000_000;

    expect(liveWaitSeconds(60, receivedLongAfterTheEpoch, receivedLongAfterTheEpoch + 5_000)).toBe(65);
    expect(liveWaitSeconds(60, 0, 5_000)).toBe(65);
  });

  it("never goes below the server's wait if the browser clock steps backwards", () => {
    expect(liveWaitSeconds(90, 10_000, 4_000)).toBe(90);
  });

  it("keeps counting past two minutes without wrapping", () => {
    expect(liveWaitSeconds(119, 0, 3_000)).toBe(122);
  });
});

describe("receiving a response", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("stamps the payload with the moment it arrived, not the moment it was requested", async () => {
    vi.setSystemTime(1_000);
    const request = new Promise<string>((resolve) => setTimeout(() => resolve("payload"), 4_000));

    const pending = receiveNow(request);
    await vi.advanceTimersByTimeAsync(4_000);

    expect(await pending).toEqual({ payload: "payload", receivedAtMs: 5_000 });
  });

  it("passes a failed request through without inventing a receipt", async () => {
    await expect(receiveNow(Promise.reject(new Error("offline")))).rejects.toThrow("offline");
  });
});

describe("wait readout", () => {
  it("counts up from receipt while a caller is still waiting", () => {
    expect(waitReadout({ status: "waiting", waitSeconds: 134 }, 1_000, 6_000)).toEqual({ verb: "Waiting", seconds: 139 });
  });

  it("keeps counting up while a caller is on a live takeover", () => {
    expect(waitReadout({ status: "taken_over", waitSeconds: 10 }, 0, 4_000)).toEqual({ verb: "Waiting", seconds: 14 });
  });

  it("freezes at the server's figure and says Waited once the caller has left", () => {
    expect(waitReadout({ status: "callback_needed", waitSeconds: 134 }, 1_000, 61_000)).toEqual({ verb: "Waited", seconds: 134 });
  });

  it("reports the same wait however much later it is read for a callback", () => {
    const subject = { status: "callback_needed", waitSeconds: 45 };

    expect(waitReadout(subject, 0, 0).seconds).toBe(waitReadout(subject, 0, 3_600_000).seconds);
  });
});
