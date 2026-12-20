export const THEME_STORAGE_KEY = "callpilot-theme";
export const DARK_SCHEME_QUERY = "(prefers-color-scheme: dark)";

export const THEME_PREFERENCES = ["light", "dark", "system"] as const;
export type ThemePreference = (typeof THEME_PREFERENCES)[number];
export type ResolvedTheme = "light" | "dark";

export function parseThemePreference(stored: string | null): ThemePreference {
  return THEME_PREFERENCES.find((preference) => preference === stored) ?? "system";
}

export function resolveTheme(preference: ThemePreference, systemPrefersDark: boolean): ResolvedTheme {
  if (preference === "system") return systemPrefersDark ? "dark" : "light";
  return preference;
}

export function applyTheme(preference: ThemePreference, root: HTMLElement, systemPrefersDark: boolean) {
  const resolved = resolveTheme(preference, systemPrefersDark);
  root.classList.toggle("dark", resolved === "dark");
  root.style.colorScheme = resolved;
}
