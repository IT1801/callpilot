import { describe, expect, it } from "vitest";
import {
  CALL_IN_PROGRESS_REASON,
  NO_CUSTOMER_REASON,
  SELECTOR_LOCKED_REASON,
  getCallControls,
  isCallInProgress,
} from "./call-controls";

describe("getCallControls", () => {
  it("blocks Start call with a visible reason until a customer is chosen", () => {
    expect(getCallControls(null, "idle")).toEqual({
      canStart: false,
      startBlockedReason: NO_CUSTOMER_REASON,
      selectorLockedReason: null,
    });
  });

  it("allows Start call once a customer is chosen", () => {
    expect(getCallControls("cust-aarav", "idle")).toEqual({
      canStart: true,
      startBlockedReason: null,
      selectorLockedReason: null,
    });
  });

  it.each(["connecting", "live"] as const)("locks the selector with a reason while %s", (phase) => {
    const controls = getCallControls("cust-aarav", phase);

    expect(controls.selectorLockedReason).toBe(SELECTOR_LOCKED_REASON);
    expect(controls.canStart).toBe(false);
    expect(controls.startBlockedReason).toBe(CALL_IN_PROGRESS_REASON);
  });

  it.each(["ended", "error"] as const)("unlocks the selector again once the call is %s", (phase) => {
    expect(getCallControls("cust-aarav", phase)).toMatchObject({
      canStart: true,
      selectorLockedReason: null,
    });
  });

  it("explains the lock in plain words", () => {
    expect(SELECTOR_LOCKED_REASON).toBe("Can't change who is calling during a call. Hang up first.");
  });
});

describe("isCallInProgress", () => {
  it.each([
    ["idle", false],
    ["connecting", true],
    ["live", true],
    ["ended", false],
    ["error", false],
  ] as const)("is %s in progress: %s", (phase, expected) => {
    expect(isCallInProgress(phase)).toBe(expected);
  });
});
