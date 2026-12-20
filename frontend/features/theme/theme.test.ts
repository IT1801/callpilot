import { describe, expect, it } from "vitest";
import { applyTheme, parseThemePreference, resolveTheme } from "./theme";

describe("parsing a stored theme preference", () => {
  it.each(["light", "dark", "system"] as const)("accepts %s", (stored) => {
    expect(parseThemePreference(stored)).toBe(stored);
  });

  it("falls back to system when nothing is stored", () => {
    expect(parseThemePreference(null)).toBe("system");
  });

  it.each(["", "Dark", "blue", "undefined"])("falls back to system for the unrecognised value %j", (stored) => {
    expect(parseThemePreference(stored)).toBe("system");
  });
});

describe("resolving a theme", () => {
  it("uses light whatever the system prefers when light is chosen", () => {
    expect(resolveTheme("light", true)).toBe("light");
  });

  it("uses dark whatever the system prefers when dark is chosen", () => {
    expect(resolveTheme("dark", false)).toBe("dark");
  });

  it("follows a dark system when system is chosen", () => {
    expect(resolveTheme("system", true)).toBe("dark");
  });

  it("follows a light system when system is chosen", () => {
    expect(resolveTheme("system", false)).toBe("light");
  });
});

describe("applying a theme to the page", () => {
  it("adds the dark class and the dark colour scheme", () => {
    const root = document.createElement("html");

    applyTheme("dark", root, false);

    expect(root.classList.contains("dark")).toBe(true);
    expect(root.style.colorScheme).toBe("dark");
  });

  it("removes the dark class and sets the light colour scheme when switching back", () => {
    const root = document.createElement("html");
    applyTheme("dark", root, false);

    applyTheme("light", root, true);

    expect(root.classList.contains("dark")).toBe(false);
    expect(root.style.colorScheme).toBe("light");
  });
});
