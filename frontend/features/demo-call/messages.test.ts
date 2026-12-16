import { describe, expect, it } from "vitest";
import { parseServerMessage } from "./messages";

describe("parseServerMessage", () => {
  it("reads a transcript line", () => {
    const raw = JSON.stringify({ type: "transcript", speaker: "ai", text: "Hello", offset_ms: 120 });

    expect(parseServerMessage(raw)).toEqual({ type: "transcript", speaker: "ai", text: "Hello", offset_ms: 120 });
  });

  it.each([
    { type: "turn_start", turn_id: 3 },
    { type: "pong", id: 7 },
    { type: "clear_audio" },
  ])("reads %o", (message) => {
    expect(parseServerMessage(JSON.stringify(message))).toEqual(message);
  });

  it.each(["not json", "{", "null", "42", JSON.stringify({ type: "mystery" }), JSON.stringify({})])(
    "ignores %s",
    (raw) => {
      expect(parseServerMessage(raw)).toBeNull();
    },
  );
});
