import { describe, expect, it } from "vitest";
import { detailLabel, outcomeLabel } from "./outcome-labels";

describe("outcomeLabel", () => {
  it.each([
    ["connected", "Connected"],
    ["no_answer", "No answer"],
    ["failed", "Failed"],
    ["opted_out", "Opted out"],
    ["promise_to_pay", "Promise to pay"],
  ])("words %s as %s", (outcome, label) => {
    expect(outcomeLabel(outcome)).toBe(label);
  });

  it("shows an outcome it does not know as it arrived rather than hiding it", () => {
    expect(outcomeLabel("escalated")).toBe("escalated");
  });
});

describe("detailLabel", () => {
  it.each([
    ["not_available", "Not available"],
    ["wrong_number", "Wrong number"],
    ["consent_refused", "Consent refused"],
    ["verification_failed", "Verification failed"],
    ["no_promise", "No promise made"],
    ["handed_to_person", "Handed to a person"],
    ["borrower_hung_up", "Borrower hung up"],
  ])("words %s as %s", (detail, label) => {
    expect(detailLabel(detail)).toBe(label);
  });

  it("shows a detail it does not know as it arrived rather than hiding it", () => {
    expect(detailLabel("line_dropped")).toBe("line_dropped");
  });
});
