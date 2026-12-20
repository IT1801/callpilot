import { renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useReloadOnChange } from "./use-reload-on-change";

describe("reload on change", () => {
  it("does not reload when it first appears", () => {
    const reload = vi.fn();

    renderHook(() => useReloadOnChange(3, reload));

    expect(reload).not.toHaveBeenCalled();
  });

  it("reloads when the token changes", () => {
    const reload = vi.fn();
    const view = renderHook(({ token }) => useReloadOnChange(token, reload), { initialProps: { token: 0 } });

    view.rerender({ token: 1 });

    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("does not reload on a re-render with the same token", () => {
    const reload = vi.fn();
    const view = renderHook(({ token }) => useReloadOnChange(token, reload), { initialProps: { token: 0 } });

    view.rerender({ token: 0 });

    expect(reload).not.toHaveBeenCalled();
  });
});
