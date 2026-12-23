"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export const PASSCODE_LENGTH = 6;
const MASK_DELAY_MS = 1000;

export type KeypadBox = { digit: string | null; isMasked: boolean };

type Entry = { id: number; digit: string; isMasked: boolean };

export type Keypad = {
  boxes: KeypadBox[];
  enteredCount: number;
  canSubmit: boolean;
  pressDigit: (digit: string) => void;
  backspace: () => void;
  submit: () => void;
};

function toBoxes(entries: Entry[]): KeypadBox[] {
  return Array.from({ length: PASSCODE_LENGTH }, (_, index) => {
    const entry = entries[index];
    return entry ? { digit: entry.digit, isMasked: entry.isMasked } : { digit: null, isMasked: false };
  });
}

export function useKeypad(onSubmit: (digits: string) => void): Keypad {
  const [entries, setEntries] = useState<Entry[]>([]);
  const nextId = useRef(0);
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>());

  const cancelTimer = useCallback((id: number) => {
    clearTimeout(timers.current.get(id));
    timers.current.delete(id);
  }, []);

  useEffect(() => {
    const pending = timers.current;
    return () => pending.forEach(clearTimeout);
  }, []);

  const maskEntry = useCallback((id: number) => {
    timers.current.delete(id);
    setEntries((current) => current.map((entry) => (entry.id === id ? { ...entry, isMasked: true } : entry)));
  }, []);

  const pressDigit = useCallback(
    (digit: string) => {
      if (entries.length >= PASSCODE_LENGTH) return;
      const id = nextId.current++;
      timers.current.set(id, setTimeout(() => maskEntry(id), MASK_DELAY_MS));
      setEntries([...entries, { id, digit, isMasked: false }]);
    },
    [entries, maskEntry],
  );

  const backspace = useCallback(() => {
    const last = entries[entries.length - 1];
    if (!last) return;
    cancelTimer(last.id);
    setEntries(entries.slice(0, -1));
  }, [entries, cancelTimer]);

  const submit = useCallback(() => {
    if (entries.length !== PASSCODE_LENGTH) return;
    onSubmit(entries.map((entry) => entry.digit).join(""));
    entries.forEach((entry) => cancelTimer(entry.id));
    setEntries([]);
  }, [entries, onSubmit, cancelTimer]);

  return {
    boxes: toBoxes(entries),
    enteredCount: entries.length,
    canSubmit: entries.length === PASSCODE_LENGTH,
    pressDigit,
    backspace,
    submit,
  };
}
