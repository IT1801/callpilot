"use client";

import { useEffect, type RefObject } from "react";
import { isTypingTarget } from "@/features/takeover/use-accept-shortcut";

export type NavigationDirection = "next" | "previous";

export const ESCALATION_ID_ATTRIBUTE = "data-escalation-id";

export function navigationDirectionFor(event: KeyboardEvent): NavigationDirection | null {
  if (event.repeat || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return null;
  const key = event.key.toLowerCase();
  if (key === "j") return "next";
  if (key === "k") return "previous";
  return null;
}

export function neighbourId(ids: string[], currentId: string | null, direction: NavigationDirection): string | null {
  const currentIndex = currentId === null ? -1 : ids.indexOf(currentId);
  if (currentIndex === -1) return ids[0] ?? null;
  const step = direction === "next" ? 1 : -1;
  return ids[Math.min(ids.length - 1, Math.max(0, currentIndex + step))];
}

function focusCard(list: HTMLElement | null, escalationId: string) {
  list?.querySelector<HTMLElement>(`[${ESCALATION_ID_ATTRIBUTE}="${CSS.escape(escalationId)}"]`)?.focus();
}

export function useInboxNavigation(
  listRef: RefObject<HTMLElement | null>,
  ids: string[],
  selectedId: string | null,
  onSelect: (escalationId: string) => void,
) {
  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      const direction = navigationDirectionFor(event);
      if (!direction || isTypingTarget(event.target)) return;
      const targetId = neighbourId(ids, selectedId, direction);
      if (!targetId) return;
      event.preventDefault();
      onSelect(targetId);
      focusCard(listRef.current, targetId);
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [listRef, ids, selectedId, onSelect]);
}
