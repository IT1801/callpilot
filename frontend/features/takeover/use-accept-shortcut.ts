"use client";

import { useEffect } from "react";

const ACCEPT_KEY = "a";

export function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  if (target.closest('[role="dialog"]')) return true;
  return ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

export function isAcceptKeyPress(event: KeyboardEvent): boolean {
  const hasModifier = event.ctrlKey || event.metaKey || event.altKey;
  return event.key.toLowerCase() === ACCEPT_KEY && !hasModifier && !event.repeat;
}

export function useAcceptShortcut(isEnabled: boolean, onAccept: () => void) {
  useEffect(() => {
    if (!isEnabled) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (!isAcceptKeyPress(event) || isTypingTarget(event.target)) return;
      event.preventDefault();
      onAccept();
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isEnabled, onAccept]);
}
