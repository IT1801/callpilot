import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { UndoToast, undoSecondsLeft } from "./undo-toast";

describe("undo seconds left", () => {
  it("counts the whole window at the moment of accepting", () => {
    expect(undoSecondsLeft(8_000, 0)).toBe(8);
  });

  it("rounds a partial second up so the toast never shows 0 early", () => {
    expect(undoSecondsLeft(8_000, 7_001)).toBe(1);
  });

  it("is zero at the deadline", () => {
    expect(undoSecondsLeft(8_000, 8_000)).toBe(0);
  });

  it("never goes negative after the deadline", () => {
    expect(undoSecondsLeft(8_000, 20_000)).toBe(0);
  });
});

describe("undo toast", () => {
  it("names the customer and counts down the seconds left", () => {
    render(<UndoToast customerName="Aarav Mehta" deadlineMs={8_000} nowMs={3_000} onUndo={() => {}} />);

    const toast = screen.getByRole("group", { name: "Takeover confirmation" });
    expect(toast).toHaveTextContent("You took over the call with Aarav Mehta.");
    expect(toast).toHaveTextContent("Undo available for 5s.");
  });

  it("offers an Undo button that undoes the takeover", async () => {
    const onUndo = vi.fn();
    render(<UndoToast customerName="Aarav Mehta" deadlineMs={8_000} nowMs={0} onUndo={onUndo} />);

    await userEvent.click(screen.getByRole("button", { name: "Undo" }));

    expect(onUndo).toHaveBeenCalledTimes(1);
  });

  it("disappears when the window has passed", () => {
    render(<UndoToast customerName="Aarav Mehta" deadlineMs={8_000} nowMs={8_000} onUndo={() => {}} />);

    expect(screen.queryByRole("group", { name: "Takeover confirmation" })).not.toBeInTheDocument();
  });
});

describe("undo toast when it expires", () => {
  function renderToast(nowMs: number, onFocusLost: () => void) {
    const toast = (now: number) => (
      <UndoToast customerName="Aarav Mehta" deadlineMs={8_000} nowMs={now} onUndo={() => {}} onFocusLost={onFocusLost} />
    );
    const view = render(toast(nowMs));
    return { expireAt: (now: number) => view.rerender(toast(now)) };
  }

  it("asks for focus to be moved when it disappears while the Undo button has focus", () => {
    const onFocusLost = vi.fn();
    const { expireAt } = renderToast(0, onFocusLost);
    screen.getByRole("button", { name: "Undo" }).focus();

    expireAt(8_000);

    expect(onFocusLost).toHaveBeenCalledTimes(1);
  });

  it("leaves focus alone when it disappears while focus is somewhere else", () => {
    const onFocusLost = vi.fn();
    const { expireAt } = renderToast(0, onFocusLost);
    expect(document.body).toHaveFocus();

    expireAt(8_000);

    expect(onFocusLost).not.toHaveBeenCalled();
  });

  it("does not ask for focus to be moved while it is still showing", () => {
    const onFocusLost = vi.fn();
    const { expireAt } = renderToast(0, onFocusLost);
    screen.getByRole("button", { name: "Undo" }).focus();

    expireAt(5_000);

    expect(onFocusLost).not.toHaveBeenCalled();
  });
});
