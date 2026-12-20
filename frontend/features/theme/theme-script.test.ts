import { describe, expect, it } from "vitest";
import { THEME_INIT_SCRIPT } from "./theme-script";
import { THEME_STORAGE_KEY } from "./theme";

type Page = { dark: boolean | null; colorScheme: string };

function runScript(options: { stored?: string | null; systemPrefersDark?: boolean; storageThrows?: boolean }): Page {
  const page: Page = { dark: null, colorScheme: "" };
  const readKeys: string[] = [];
  const localStorage = {
    getItem(key: string) {
      readKeys.push(key);
      if (options.storageThrows) throw new Error("storage blocked");
      return options.stored ?? null;
    },
  };
  const matchMedia = () => ({ matches: options.systemPrefersDark ?? false });
  const documentElement = {
    classList: { toggle: (_name: string, force: boolean) => void (page.dark = force) },
    style: {
      set colorScheme(value: string) {
        page.colorScheme = value;
      },
    },
  };
  new Function("localStorage", "matchMedia", "document", THEME_INIT_SCRIPT)(localStorage, matchMedia, { documentElement });
  if (!options.storageThrows) expect(readKeys).toEqual([THEME_STORAGE_KEY]);
  return page;
}

describe("theme init script", () => {
  it("makes the page dark when dark is stored, even if the system is light", () => {
    expect(runScript({ stored: "dark", systemPrefersDark: false })).toEqual({ dark: true, colorScheme: "dark" });
  });

  it("makes the page light when light is stored, even if the system is dark", () => {
    expect(runScript({ stored: "light", systemPrefersDark: true })).toEqual({ dark: false, colorScheme: "light" });
  });

  it("follows a dark system when system is stored", () => {
    expect(runScript({ stored: "system", systemPrefersDark: true })).toEqual({ dark: true, colorScheme: "dark" });
  });

  it("follows a dark system when nothing is stored", () => {
    expect(runScript({ stored: null, systemPrefersDark: true })).toEqual({ dark: true, colorScheme: "dark" });
  });

  it("follows a light system when nothing is stored", () => {
    expect(runScript({ stored: null, systemPrefersDark: false })).toEqual({ dark: false, colorScheme: "light" });
  });

  it("treats an unrecognised stored value as system", () => {
    expect(runScript({ stored: "purple", systemPrefersDark: true })).toEqual({ dark: true, colorScheme: "dark" });
  });

  it("leaves the page alone instead of throwing when storage is blocked", () => {
    expect(runScript({ storageThrows: true, systemPrefersDark: true })).toEqual({ dark: null, colorScheme: "" });
  });
});
