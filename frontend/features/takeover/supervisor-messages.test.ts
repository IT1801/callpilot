import { describe, expect, it } from "vitest";
import { parseSupervisorMessage } from "./supervisor-messages";

describe("parsing messages from the call", () => {
  it("reads connected", () => {
    expect(parseSupervisorMessage('{"type":"connected"}')).toEqual({ type: "connected" });
  });

  it("reads released", () => {
    expect(parseSupervisorMessage('{"type":"released"}')).toEqual({ type: "released" });
  });

  it.each(["supervisor_ended", "caller_disconnected", "supervisor_left"])("reads call_ended with cause %s", (cause) => {
    expect(parseSupervisorMessage(JSON.stringify({ type: "call_ended", cause }))).toEqual({
      type: "call_ended",
      cause,
    });
  });

  it("ignores a call_ended with an unknown cause", () => {
    expect(parseSupervisorMessage('{"type":"call_ended","cause":"aliens"}')).toBeNull();
  });

  it("ignores a call_ended with no cause", () => {
    expect(parseSupervisorMessage('{"type":"call_ended","cause":null}')).toBeNull();
  });

  it("ignores unknown message types", () => {
    expect(parseSupervisorMessage('{"type":"pong"}')).toBeNull();
  });

  it("ignores text that is not JSON", () => {
    expect(parseSupervisorMessage("not json")).toBeNull();
  });

  it("ignores JSON that is not a message", () => {
    expect(parseSupervisorMessage("null")).toBeNull();
  });
});
