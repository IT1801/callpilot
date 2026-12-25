import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DtmfSentStatus, Keypad } from "./keypad";

const MASK_DELAY_MS = 1000;
const MASK = "•";

function renderKeypad() {
  const onSubmit = vi.fn();
  const view = render(<Keypad onSubmit={onSubmit} />);
  return { onSubmit, ...view };
}

function keypadRegion() {
  return screen.getByRole("group", { name: "Passcode keypad" });
}

function boxes(): string[] {
  const container = keypadRegion().querySelector('div[aria-hidden="true"]');
  return Array.from(container?.children ?? []).map((box) => box.textContent ?? "");
}

function pressKey(digit: string) {
  fireEvent.click(screen.getByRole("button", { name: `Digit ${digit}` }));
}

function typeOnKeyboard(...keys: string[]) {
  keys.forEach((key) => fireEvent.keyDown(keypadRegion(), { key }));
}

describe("Keypad", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  describe("passcode boxes", () => {
    it("shows 6 empty boxes before anything is entered", () => {
      renderKeypad();

      expect(boxes()).toEqual(["", "", "", "", "", ""]);
    });

    it("shows a digit in the clear right after it is entered", () => {
      renderKeypad();

      pressKey("4");

      expect(boxes()).toEqual(["4", "", "", "", "", ""]);
    });

    it("masks a digit once 1 second has passed", () => {
      renderKeypad();
      pressKey("4");

      act(() => vi.advanceTimersByTime(MASK_DELAY_MS));

      expect(boxes()).toEqual([MASK, "", "", "", "", ""]);
    });

    it("keeps a digit visible just before the 1 second mark", () => {
      renderKeypad();
      pressKey("4");

      act(() => vi.advanceTimersByTime(MASK_DELAY_MS - 1));

      expect(boxes()[0]).toBe("4");
    });

    it("masks each digit on its own 1 second timer", () => {
      renderKeypad();
      pressKey("1");
      act(() => vi.advanceTimersByTime(600));
      pressKey("2");

      act(() => vi.advanceTimersByTime(400));
      expect(boxes().slice(0, 2)).toEqual([MASK, "2"]);

      act(() => vi.advanceTimersByTime(600));
      expect(boxes().slice(0, 2)).toEqual([MASK, MASK]);
    });

    it("never leaves a digit in the page text of masked boxes", () => {
      renderKeypad();
      typeOnKeyboard("9", "8", "7");

      act(() => vi.advanceTimersByTime(MASK_DELAY_MS));

      expect(boxes().join("")).not.toMatch(/\d/);
    });
  });

  describe("on-screen keys", () => {
    it("enters each digit pressed in order", () => {
      renderKeypad();

      ["1", "2", "3"].forEach(pressKey);

      expect(boxes().slice(0, 3)).toEqual(["1", "2", "3"]);
    });

    it("offers digits 0 to 9", () => {
      renderKeypad();

      for (const digit of "0123456789") {
        expect(screen.getByRole("button", { name: `Digit ${digit}` })).toBeEnabled();
      }
    });

    it("marks the star and pound keys as unavailable", () => {
      renderKeypad();

      expect(screen.getByRole("button", { name: "Star key (not used)" })).toBeDisabled();
      expect(screen.getByRole("button", { name: "Pound key (not used)" })).toBeDisabled();
    });

    it("ignores a seventh digit", () => {
      renderKeypad();

      "1234567".split("").forEach(pressKey);

      expect(boxes().join("")).toBe("123456");
    });

    it("still sends the first 6 digits after a seventh is ignored", () => {
      const { onSubmit } = renderKeypad();
      "1234567".split("").forEach(pressKey);

      typeOnKeyboard("Enter");

      expect(onSubmit).toHaveBeenCalledExactlyOnceWith("123456");
    });

    it("removes the last digit with the Delete button", () => {
      renderKeypad();
      ["1", "2"].forEach(pressKey);

      fireEvent.click(screen.getByRole("button", { name: "Delete" }));

      expect(boxes().slice(0, 2)).toEqual(["1", ""]);
    });

    it("disables Delete when nothing is entered", () => {
      renderKeypad();

      expect(screen.getByRole("button", { name: "Delete" })).toBeDisabled();
    });
  });

  describe("physical keys", () => {
    it("enters digits typed on the keyboard", () => {
      renderKeypad();

      typeOnKeyboard("5", "0");

      expect(boxes().slice(0, 2)).toEqual(["5", "0"]);
    });

    it.each(["a", "Z", " ", "-", "Tab", "ArrowUp", "10"])("ignores the %j key", (key) => {
      renderKeypad();

      typeOnKeyboard(key);

      expect(boxes()).toEqual(["", "", "", "", "", ""]);
    });

    it("removes the last digit on Backspace", () => {
      renderKeypad();
      typeOnKeyboard("1", "2", "3", "Backspace");

      expect(boxes().slice(0, 3)).toEqual(["1", "2", ""]);
    });

    it("does nothing on Backspace when empty", () => {
      renderKeypad();

      typeOnKeyboard("Backspace");

      expect(boxes()).toEqual(["", "", "", "", "", ""]);
    });

    it("lets a deleted digit be re-entered and masks the new one on its own timer", () => {
      renderKeypad();
      typeOnKeyboard("1");
      act(() => vi.advanceTimersByTime(800));
      typeOnKeyboard("Backspace", "2");

      act(() => vi.advanceTimersByTime(300));

      expect(boxes()[0]).toBe("2");
    });

    it("stops the default browser action for keys it handles", () => {
      renderKeypad();

      const wasNotPrevented = fireEvent.keyDown(keypadRegion(), { key: "5" });

      expect(wasNotPrevented).toBe(false);
    });

    it("leaves keys it does not handle to the browser", () => {
      renderKeypad();

      const wasNotPrevented = fireEvent.keyDown(keypadRegion(), { key: "Tab" });

      expect(wasNotPrevented).toBe(true);
    });
  });

  describe("progress announcement", () => {
    it("announces 0 of 6 digits when nothing is entered", () => {
      renderKeypad();

      expect(screen.getByRole("status")).toHaveTextContent("0 of 6 digits entered");
    });

    it("announces '3 of 6 digits entered' after three digits", () => {
      renderKeypad();

      typeOnKeyboard("1", "2", "3");

      expect(screen.getByRole("status")).toHaveTextContent("3 of 6 digits entered");
    });

    it("updates the announcement after Backspace", () => {
      renderKeypad();
      typeOnKeyboard("1", "2", "3", "Backspace");

      expect(screen.getByRole("status")).toHaveTextContent("2 of 6 digits entered");
    });

    it("is a polite live region and never reads out the digits", () => {
      renderKeypad();
      typeOnKeyboard("7", "7");

      const status = screen.getByRole("status");
      expect(status).toHaveAttribute("aria-live", "polite");
      expect(status.textContent).not.toContain("7");
    });
  });

  describe("submitting", () => {
    it("sends the 6 digits in order on Enter", () => {
      const { onSubmit } = renderKeypad();
      typeOnKeyboard(..."482915".split(""));

      typeOnKeyboard("Enter");

      expect(onSubmit).toHaveBeenCalledExactlyOnceWith("482915");
    });

    it("sends the 6 digits when Send code is clicked", () => {
      const { onSubmit } = renderKeypad();
      "123456".split("").forEach(pressKey);

      fireEvent.click(screen.getByRole("button", { name: "Send code" }));

      expect(onSubmit).toHaveBeenCalledExactlyOnceWith("123456");
    });

    it.each([0, 1, 5])("sends nothing on Enter with only %i digits", (count) => {
      const { onSubmit } = renderKeypad();
      typeOnKeyboard(..."123456".slice(0, count).split(""));

      typeOnKeyboard("Enter");

      expect(onSubmit).not.toHaveBeenCalled();
    });

    it("keeps Send code disabled until 6 digits are in", () => {
      renderKeypad();
      typeOnKeyboard(..."12345".split(""));

      expect(screen.getByRole("button", { name: "Send code" })).toBeDisabled();

      typeOnKeyboard("6");

      expect(screen.getByRole("button", { name: "Send code" })).toBeEnabled();
    });

    it("sends only once when Enter is pressed twice", () => {
      const { onSubmit } = renderKeypad();
      typeOnKeyboard(..."123456".split(""));

      typeOnKeyboard("Enter", "Enter");

      expect(onSubmit).toHaveBeenCalledTimes(1);
    });

    it("clears the boxes and count after sending", () => {
      const { onSubmit } = renderKeypad();
      typeOnKeyboard(..."123456".split(""));

      typeOnKeyboard("Enter");

      expect(onSubmit).toHaveBeenCalled();
      expect(boxes()).toEqual(["", "", "", "", "", ""]);
      expect(screen.getByRole("status")).toHaveTextContent("0 of 6 digits entered");
    });

    it("does not re-send the old digits if the caller enters a new code afterwards", () => {
      const { onSubmit } = renderKeypad();
      typeOnKeyboard(..."123456".split(""));
      typeOnKeyboard("Enter");
      typeOnKeyboard(..."654321".split(""));

      typeOnKeyboard("Enter");

      expect(onSubmit.mock.calls).toEqual([["123456"], ["654321"]]);
    });

    it("leaves no stale mask timer that could re-mask a digit typed after sending", () => {
      renderKeypad();
      typeOnKeyboard(..."123456".split(""));
      typeOnKeyboard("Enter");
      act(() => vi.advanceTimersByTime(900));
      typeOnKeyboard("8");

      act(() => vi.advanceTimersByTime(200));

      expect(boxes()[0]).toBe("8");
    });
  });

  describe("privacy", () => {
    it("never writes the digits to the console", () => {
      const spies = (["log", "info", "warn", "error", "debug"] as const).map((method) =>
        vi.spyOn(console, method).mockImplementation(() => {}),
      );
      renderKeypad();

      typeOnKeyboard(..."482915".split(""), "Backspace", "5", "Enter");
      act(() => vi.advanceTimersByTime(MASK_DELAY_MS));

      for (const spy of spies) expect(spy).not.toHaveBeenCalled();
    });

    it("does not put the digits in any accessible name or attribute", () => {
      renderKeypad();
      typeOnKeyboard(..."482915".split(""));

      const region = keypadRegion();
      const attributes = Array.from(region.querySelectorAll("*")).flatMap((element) =>
        Array.from(element.attributes).map((attribute) => attribute.value),
      );
      expect(attributes.join(" ")).not.toContain("482915");
    });
  });

  describe("accessibility", () => {
    it("exposes a named group that can take keyboard focus", () => {
      renderKeypad();

      expect(keypadRegion()).toHaveAttribute("tabindex", "0");
    });

    it("moves focus to the keypad when it appears so keys work straight away", () => {
      renderKeypad();

      expect(keypadRegion()).toHaveFocus();
    });

    it("has a heading that tells the caller what to enter", () => {
      renderKeypad();

      expect(screen.getByRole("heading", { name: "Enter the 6-digit code from the text message" })).toBeVisible();
    });

    it("hides the visual boxes from screen readers, which hear the count instead", () => {
      renderKeypad();

      expect(keypadRegion().querySelector('div[aria-hidden="true"]')).toHaveClass("flex");
    });

    it("lets keyboard users reach each key and button with Tab", async () => {
      vi.useRealTimers();
      const user = userEvent.setup();
      renderKeypad();

      await user.tab();

      expect(screen.getByRole("button", { name: "Digit 1" })).toHaveFocus();
    });

    it("accepts a digit key typed while a key button has focus", async () => {
      vi.useRealTimers();
      const user = userEvent.setup();
      renderKeypad();
      await user.tab();

      await user.keyboard("7");

      expect(boxes()[0]).toBe("7");
    });

    it("sends once when Enter is pressed on a full code, even with a button focused", async () => {
      vi.useRealTimers();
      const user = userEvent.setup();
      const { onSubmit } = renderKeypad();
      await user.keyboard("123456");
      await user.tab();

      await user.keyboard("{Enter}");

      expect(onSubmit).toHaveBeenCalledExactlyOnceWith("123456");
    });
  });
});

describe("DtmfSentStatus", () => {
  it("tells the caller the code was sent", () => {
    render(<DtmfSentStatus />);

    expect(screen.getByRole("status")).toHaveTextContent("DTMF sent");
  });
});
