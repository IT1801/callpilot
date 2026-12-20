import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/api";
import {
  alreadyTakenOverMessage,
  describeTakeoverFailure,
  isCallerLeft,
  readRefusal,
} from "./takeover-failures";

const refusal = (code: string, extra: Record<string, unknown> = {}) =>
  new ApiError(409, "Conflict", { code, message: "server text", takenOverBy: null, ...extra });

describe("describing a takeover failure", () => {
  it("names the supervisor who got there first", () => {
    const error = refusal("already_taken_over", { takenOverBy: "Meera Iyer" });

    expect(describeTakeoverFailure(error, "fallback")).toBe("Already taken over by Meera Iyer");
  });

  it("falls back to another supervisor when the refusal has no name", () => {
    expect(alreadyTakenOverMessage(null)).toBe("Already taken over by another supervisor");
    expect(alreadyTakenOverMessage(undefined)).toBe("Already taken over by another supervisor");
    expect(alreadyTakenOverMessage("")).toBe("Already taken over by another supervisor");
  });

  it.each([
    ["supervisor_in_takeover", "You're already in a takeover. End that call before accepting another."],
    ["caller_left", "Caller has left the call"],
    ["already_resolved", "This escalation is already resolved."],
    ["not_your_takeover", "This takeover belongs to another supervisor."],
    ["undo_window_closed", "The undo window has closed."],
  ])("says the right thing for %s", (code, message) => {
    expect(describeTakeoverFailure(refusal(code), "fallback")).toBe(message);
  });

  it("uses the fallback for a refusal code it does not know", () => {
    expect(describeTakeoverFailure(refusal("brand_new_code"), "fallback")).toBe("fallback");
  });

  it("says the escalation was not found for a 404", () => {
    expect(describeTakeoverFailure(new ApiError(404, "Not found"), "fallback")).toBe("Escalation not found");
  });

  it("uses the fallback for a server error", () => {
    expect(describeTakeoverFailure(new ApiError(500, "Boom"), "fallback")).toBe("fallback");
  });

  it("uses the fallback for a network failure", () => {
    expect(describeTakeoverFailure(new TypeError("Failed to fetch"), "fallback")).toBe("fallback");
  });
});

describe("reading a refusal", () => {
  it("reads the code and message from a 409 body", () => {
    expect(readRefusal(refusal("caller_left"))?.code).toBe("caller_left");
  });

  it("is not fooled by a 409 without a body", () => {
    expect(readRefusal(new ApiError(409, "Conflict"))).toBeNull();
  });

  it("is not fooled by a non-409 that has a refusal-shaped body", () => {
    expect(readRefusal(new ApiError(400, "Bad", { code: "caller_left" }))).toBeNull();
  });

  it("is not fooled by something that is not an ApiError", () => {
    expect(readRefusal({ status: 409, body: { code: "caller_left" } })).toBeNull();
  });
});

describe("telling when the caller left", () => {
  it("is true for a caller_left refusal", () => {
    expect(isCallerLeft(refusal("caller_left"))).toBe(true);
  });

  it("is false for any other refusal", () => {
    expect(isCallerLeft(refusal("undo_window_closed"))).toBe(false);
  });
});
