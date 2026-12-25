import { describe, expect, it } from "vitest";
import {
  formatCallDuration,
  formatDuration,
  formatIstDate,
  formatIstTime,
  formatRupees,
  formatRupeesFromPaise,
} from "./format";

describe("formatIstTime", () => {
  it("shows the 24-hour India time for a UTC timestamp", () => {
    expect(formatIstTime("2026-03-02T10:00:00Z")).toBe("15:30:00");
  });

  it("rolls over midnight in India time", () => {
    expect(formatIstTime("2026-03-02T19:00:00Z")).toBe("00:30:00");
  });
});

describe("formatIstDate", () => {
  it("shows the date in India time, not UTC", () => {
    expect(formatIstDate("2026-03-02T19:00:00Z")).toBe("3 Mar 2026");
  });

  it("keeps the same day when India time has not rolled over", () => {
    expect(formatIstDate("2026-03-02T10:00:00Z")).toBe("2 Mar 2026");
  });
});

describe("formatDuration", () => {
  it.each([
    [0, "00:00"],
    [999, "00:00"],
    [1000, "00:01"],
    [134_000, "02:14"],
    [3_599_000, "59:59"],
    [3_600_000, "1:00:00"],
    [3_723_000, "1:02:03"],
  ])("formats %i ms as %s", (ms, expected) => {
    expect(formatDuration(ms)).toBe(expected);
  });

  it("never shows a negative duration", () => {
    expect(formatDuration(-5000)).toBe("00:00");
  });
});

describe("formatCallDuration", () => {
  const startedAt = "2026-03-02T10:00:00Z";

  it("uses the end time for a finished call", () => {
    expect(formatCallDuration(startedAt, "2026-03-02T10:02:14Z", Date.parse("2026-03-02T11:00:00Z"))).toBe(
      "02:14",
    );
  });

  it("counts up to now for a call still in progress", () => {
    expect(formatCallDuration(startedAt, null, Date.parse("2026-03-02T10:00:45Z"))).toBe("00:45");
  });
});

describe("formatRupees", () => {
  it("shows a whole amount with the rupee sign and no decimals", () => {
    expect(formatRupees(36900)).toBe("₹36,900");
  });

  it("shows two decimals when the amount has paise", () => {
    expect(formatRupees(1234.5)).toBe("₹1,234.50");
  });

  it("groups digits the Indian way, in lakhs", () => {
    expect(formatRupees(1234567)).toBe("₹12,34,567");
  });

  it("shows zero as a whole amount", () => {
    expect(formatRupees(0)).toBe("₹0");
  });
});

describe("formatRupeesFromPaise", () => {
  it("turns paise into whole rupees when there are no odd paise", () => {
    expect(formatRupeesFromPaise(3_690_000)).toBe("₹36,900");
  });

  it("keeps the paise when there are some", () => {
    expect(formatRupeesFromPaise(123_450)).toBe("₹1,234.50");
  });

  it("shows fewer than 100 paise as a fraction of a rupee", () => {
    expect(formatRupeesFromPaise(50)).toBe("₹0.50");
  });
});
