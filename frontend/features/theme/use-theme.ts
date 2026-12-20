"use client";

import { useCallback, useEffect, useSyncExternalStore } from "react";
import {
  applyTheme,
  DARK_SCHEME_QUERY,
  parseThemePreference,
  THEME_STORAGE_KEY,
  type ThemePreference,
} from "./theme";

const preferenceListeners = new Set<() => void>();

function subscribeToPreference(listener: () => void) {
  preferenceListeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    preferenceListeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

function readStoredPreference(): ThemePreference {
  return parseThemePreference(window.localStorage.getItem(THEME_STORAGE_KEY));
}

function storePreference(preference: ThemePreference) {
  window.localStorage.setItem(THEME_STORAGE_KEY, preference);
  preferenceListeners.forEach((listener) => listener());
}

function readSystemPrefersDark(): boolean {
  return window.matchMedia?.(DARK_SCHEME_QUERY).matches ?? false;
}

export function useTheme() {
  const preference = useSyncExternalStore(subscribeToPreference, readStoredPreference, () => "system" as const);

  useEffect(() => {
    applyTheme(preference, document.documentElement, readSystemPrefersDark());
    if (preference !== "system") return;
    const query = window.matchMedia?.(DARK_SCHEME_QUERY);
    if (!query) return;
    const followSystem = () => applyTheme("system", document.documentElement, query.matches);
    query.addEventListener("change", followSystem);
    return () => query.removeEventListener("change", followSystem);
  }, [preference]);

  const setPreference = useCallback((next: ThemePreference) => storePreference(next), []);
  return { preference, setPreference };
}
