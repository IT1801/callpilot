import { fireEvent, render, renderHook } from "@testing-library/react";
import type { ReactElement } from "react";
import { describe, expect, it, vi } from "vitest";
import { useAcceptShortcut } from "./use-accept-shortcut";

function pressA(target: Element | Window = window, init: KeyboardEventInit = {}) {
  const event = new KeyboardEvent("keydown", { key: "a", bubbles: true, cancelable: true, ...init });
  target.dispatchEvent(event);
  return event;
}

function withShortcut(isEnabled = true) {
  const onAccept = vi.fn();
  const hook = renderHook(({ enabled }) => useAcceptShortcut(enabled, onAccept), {
    initialProps: { enabled: isEnabled },
  });
  return { onAccept, ...hook };
}

describe("the A shortcut", () => {
  it("accepts when A is pressed", () => {
    const { onAccept } = withShortcut();

    pressA();

    expect(onAccept).toHaveBeenCalledTimes(1);
  });

  it("accepts for a capital A too", () => {
    const { onAccept } = withShortcut();

    pressA(window, { key: "A", shiftKey: true });

    expect(onAccept).toHaveBeenCalledTimes(1);
  });

  it("stops the browser's own handling of the key it used", () => {
    withShortcut();

    expect(pressA().defaultPrevented).toBe(true);
  });

  it("does nothing when accepting is not available", () => {
    const { onAccept } = withShortcut(false);

    pressA();

    expect(onAccept).not.toHaveBeenCalled();
  });

  it("starts working when accepting becomes available", () => {
    const { onAccept, rerender } = withShortcut(false);

    rerender({ enabled: true });
    pressA();

    expect(onAccept).toHaveBeenCalledTimes(1);
  });

  it("stops working when accepting stops being available", () => {
    const { onAccept, rerender } = withShortcut(true);

    rerender({ enabled: false });
    pressA();

    expect(onAccept).not.toHaveBeenCalled();
  });

  it("stops listening when the screen goes away", () => {
    const { onAccept, unmount } = withShortcut();

    unmount();
    pressA();

    expect(onAccept).not.toHaveBeenCalled();
  });

  it.each(["ctrlKey", "metaKey", "altKey"] as const)("ignores A with %s held", (modifier) => {
    const { onAccept } = withShortcut();

    const event = pressA(window, { [modifier]: true });

    expect(onAccept).not.toHaveBeenCalled();
    expect(event.defaultPrevented).toBe(false);
  });

  it("ignores a held-down key repeating", () => {
    const { onAccept } = withShortcut();

    pressA(window, { repeat: true });

    expect(onAccept).not.toHaveBeenCalled();
  });

  it("ignores other keys", () => {
    const { onAccept } = withShortcut();

    pressA(window, { key: "b" });
    pressA(window, { key: "Enter" });

    expect(onAccept).not.toHaveBeenCalled();
  });
});

describe("the A shortcut while typing", () => {
  function pressInside(markup: ReactElement, selector: string) {
    const onAccept = vi.fn();
    renderHook(() => useAcceptShortcut(true, onAccept));
    const view = render(markup);
    const target = view.container.querySelector(selector) as HTMLElement;
    pressA(target);
    return onAccept;
  }

  it.each([
    ["a text box", <input key="i" />, "input"],
    ["a text area", <textarea key="t" />, "textarea"],
    ["a select", <select key="s" />, "select"],
    ["a dialog", <div key="d" role="dialog"><button>Close</button></div>, "button"],
  ])("is ignored inside %s", (_name, markup, selector) => {
    expect(pressInside(markup, selector)).not.toHaveBeenCalled();
  });

  it("is ignored inside editable content", () => {
    const onAccept = vi.fn();
    renderHook(() => useAcceptShortcut(true, onAccept));
    const view = render(<div data-testid="editor" />);
    const editor = view.getByTestId("editor");
    Object.defineProperty(editor, "isContentEditable", { value: true });

    pressA(editor);

    expect(onAccept).not.toHaveBeenCalled();
  });

  it("still works when a button has focus", () => {
    expect(pressInside(<button type="button">Select</button>, "button")).toHaveBeenCalledTimes(1);
  });

  it("works from the document body", () => {
    const onAccept = vi.fn();
    renderHook(() => useAcceptShortcut(true, onAccept));

    fireEvent.keyDown(document.body, { key: "a" });

    expect(onAccept).toHaveBeenCalledTimes(1);
  });
});
