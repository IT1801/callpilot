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

describe("parseServerMessage call_state", () => {
  const parse = (message: object) => parseServerMessage(JSON.stringify(message));

  it.each(["T0", "T1", "T2"])("reads tier %s", (tier) => {
    expect(parse({ type: "call_state", tier, awaitingPasscode: false })).toEqual({
      type: "call_state",
      tier,
      awaitingPasscode: false,
    });
  });

  it("reads awaitingPasscode true", () => {
    expect(parse({ type: "call_state", tier: "T1", awaitingPasscode: true })).toEqual({
      type: "call_state",
      tier: "T1",
      awaitingPasscode: true,
    });
  });

  it.each(["T3", "t1", "", null, 1, undefined])("drops a call_state with tier %j", (tier) => {
    expect(parse({ type: "call_state", tier, awaitingPasscode: false })).toBeNull();
  });

  it.each(["true", "false", 1, 0, null, undefined])("drops a call_state with awaitingPasscode %j", (awaitingPasscode) => {
    expect(parse({ type: "call_state", tier: "T1", awaitingPasscode })).toBeNull();
  });
});

describe("parseServerMessage transcript action", () => {
  const cardBlocked = {
    kind: "card_blocked",
    reference: "REF-YRSMHQ2A",
    cards: [{ type: "debit", lastFour: "6183" }],
  };
  const line = { type: "transcript", speaker: "ai", text: "Done", offset_ms: 5 };
  const parse = (message: object) => parseServerMessage(JSON.stringify(message));

  it("keeps a card_blocked action on the line", () => {
    expect(parse({ ...line, action: cardBlocked })).toEqual({ ...line, action: cardBlocked });
  });

  it("leaves a line without an action unchanged", () => {
    expect(parse(line)).toEqual(line);
  });

  it.each([
    ["an unknown kind", { kind: "refund_issued", reference: "REF-1", cards: [] }],
    ["a missing reference", { kind: "card_blocked", cards: [] }],
    ["a missing card list", { kind: "card_blocked", reference: "REF-1" }],
    ["a non-array card list", { kind: "card_blocked", reference: "REF-1", cards: "6183" }],
    ["a null action", null],
    ["a string action", "card_blocked"],
  ])("strips %s but keeps the line", (_name, action) => {
    const parsed = parse({ ...line, action });

    expect(parsed).toEqual(line);
    expect(parsed).not.toHaveProperty("action");
  });
});
