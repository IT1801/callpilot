import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { THEME_STORAGE_KEY } from "./theme";
import { ThemeToggle } from "./theme-toggle";

type SystemScheme = { setDark: (isDark: boolean) => void; activeListenerCount: () => number };

function stubSystemScheme(initiallyDark: boolean): SystemScheme {
  let matches = initiallyDark;
  const listeners = new Set<() => void>();
  vi.stubGlobal("matchMedia", () => ({
    get matches() {
      return matches;
    },
    addEventListener: (_type: string, listener: () => void) => listeners.add(listener),
    removeEventListener: (_type: string, listener: () => void) => listeners.delete(listener),
  }));
  return {
    setDark(isDark) {
      matches = isDark;
      act(() => listeners.forEach((listener) => listener()));
    },
    activeListenerCount: () => listeners.size,
  };
}

const root = () => document.documentElement;
const option = (name: string) => screen.getByRole("button", { name });
const isDark = () => root().classList.contains("dark");

function storeFromAnotherTab(value: string | null) {
  if (value === null) localStorage.removeItem(THEME_STORAGE_KEY);
  else localStorage.setItem(THEME_STORAGE_KEY, value);
  act(() => {
    window.dispatchEvent(new StorageEvent("storage", { key: THEME_STORAGE_KEY, newValue: value }));
  });
}

describe("theme toggle", () => {
  beforeEach(() => {
    localStorage.clear();
    root().className = "";
    root().style.colorScheme = "";
  });
  afterEach(() => vi.unstubAllGlobals());

  it("starts on System when nothing is stored", () => {
    stubSystemScheme(false);

    render(<ThemeToggle />);

    expect(option("System")).toHaveAttribute("aria-pressed", "true");
    expect(option("Light")).toHaveAttribute("aria-pressed", "false");
    expect(option("Dark")).toHaveAttribute("aria-pressed", "false");
  });

  it("shows the stored choice as pressed", () => {
    stubSystemScheme(false);
    localStorage.setItem(THEME_STORAGE_KEY, "dark");

    render(<ThemeToggle />);

    expect(option("Dark")).toHaveAttribute("aria-pressed", "true");
    expect(option("System")).toHaveAttribute("aria-pressed", "false");
  });

  it("switches the page to dark and presses Dark when chosen", async () => {
    stubSystemScheme(false);
    render(<ThemeToggle />);

    await userEvent.click(option("Dark"));

    expect(option("Dark")).toHaveAttribute("aria-pressed", "true");
    expect(option("System")).toHaveAttribute("aria-pressed", "false");
    expect(isDark()).toBe(true);
    expect(root().style.colorScheme).toBe("dark");
  });

  it("switches the page back to light when Light is chosen on a dark system", async () => {
    stubSystemScheme(true);
    render(<ThemeToggle />);
    expect(isDark()).toBe(true);

    await userEvent.click(option("Light"));

    expect(isDark()).toBe(false);
    expect(root().style.colorScheme).toBe("light");
  });

  it("remembers the choice for the next visit", async () => {
    stubSystemScheme(false);
    render(<ThemeToggle />);

    await userEvent.click(option("Dark"));

    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
  });

  it("restores a remembered choice on the next visit", () => {
    stubSystemScheme(false);
    localStorage.setItem(THEME_STORAGE_KEY, "dark");

    render(<ThemeToggle />);

    expect(isDark()).toBe(true);
  });

  it("follows the system as it changes while System is chosen", () => {
    const system = stubSystemScheme(false);
    render(<ThemeToggle />);
    expect(isDark()).toBe(false);

    system.setDark(true);
    expect(isDark()).toBe(true);

    system.setDark(false);
    expect(isDark()).toBe(false);
  });

  it("ignores system changes once an explicit choice is made", async () => {
    const system = stubSystemScheme(false);
    render(<ThemeToggle />);
    await userEvent.click(option("Light"));

    system.setDark(true);

    expect(isDark()).toBe(false);
    expect(system.activeListenerCount()).toBe(0);
  });

  it("stops listening to the system when it is removed", () => {
    const system = stubSystemScheme(false);
    const { unmount } = render(<ThemeToggle />);

    unmount();

    expect(system.activeListenerCount()).toBe(0);
  });

  it("follows a choice made in another tab", () => {
    stubSystemScheme(false);
    render(<ThemeToggle />);

    storeFromAnotherTab("dark");

    expect(option("Dark")).toHaveAttribute("aria-pressed", "true");
    expect(isDark()).toBe(true);
  });

  it("returns to System when the other tab clears the choice", () => {
    stubSystemScheme(false);
    localStorage.setItem(THEME_STORAGE_KEY, "dark");
    render(<ThemeToggle />);

    storeFromAnotherTab(null);

    expect(option("System")).toHaveAttribute("aria-pressed", "true");
    expect(isDark()).toBe(false);
  });

  it("keeps two toggles on the same page in step", async () => {
    stubSystemScheme(false);
    render(
      <>
        <ThemeToggle />
        <ThemeToggle />
      </>,
    );

    await userEvent.click(screen.getAllByRole("button", { name: "Dark" })[0]);

    expect(screen.getAllByRole("button", { name: "Dark" }).map((button) => button.getAttribute("aria-pressed"))).toEqual(["true", "true"]);
  });
});
