import { describe, expect, it } from "vitest";
import { getAcceptAvailability } from "./accept-availability";

const FREE = { startingEscalationId: null, isInTakeover: false };

describe("accept availability", () => {
  it("lets a supervisor accept a waiting escalation, with no reason shown", () => {
    expect(getAcceptAvailability({ status: "waiting", takenOverBy: null }, FREE)).toEqual({
      canAccept: true,
      reason: null,
    });
  });

  it("blocks callback-needed escalations with the reason Caller has left the call", () => {
    expect(getAcceptAvailability({ status: "callback_needed", takenOverBy: null }, FREE)).toEqual({
      canAccept: false,
      reason: "Caller has left the call",
    });
  });

  it("blocks an escalation another supervisor has, naming them", () => {
    expect(getAcceptAvailability({ status: "taken_over", takenOverBy: "Meera Iyer" }, FREE)).toEqual({
      canAccept: false,
      reason: "Already taken over by Meera Iyer",
    });
  });

  it("falls back to another supervisor when the name is not known", () => {
    expect(getAcceptAvailability({ status: "taken_over", takenOverBy: null }, FREE).reason).toBe(
      "Already taken over by another supervisor",
    );
  });

  it("blocks a resolved escalation", () => {
    expect(getAcceptAvailability({ status: "resolved", takenOverBy: "Priya Nair" }, FREE)).toEqual({
      canAccept: false,
      reason: "This escalation is already resolved.",
    });
  });

  it("blocks a supervisor already in a takeover and tells them why", () => {
    expect(
      getAcceptAvailability({ status: "waiting", takenOverBy: null }, { ...FREE, isInTakeover: true }),
    ).toEqual({
      canAccept: false,
      reason: "You're already in a takeover. End that call before accepting another.",
    });
  });

  it("blocks a second accept while one is starting", () => {
    expect(
      getAcceptAvailability({ status: "waiting", takenOverBy: null }, { ...FREE, startingEscalationId: "esc-9" }),
    ).toEqual({ canAccept: false, reason: "Starting the takeover…" });
  });

  it("gives the caller-left reason priority over being in a takeover", () => {
    const availability = getAcceptAvailability(
      { status: "callback_needed", takenOverBy: null },
      { ...FREE, isInTakeover: true },
    );

    expect(availability.reason).toBe("Caller has left the call");
  });
});
