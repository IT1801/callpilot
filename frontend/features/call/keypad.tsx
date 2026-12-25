"use client";

import { CircleCheck, Delete, Send } from "lucide-react";
import { useEffect, useRef, type KeyboardEvent } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { PASSCODE_LENGTH, useKeypad, type KeypadBox } from "./use-keypad";

const KEY_ROWS = [
  ["1", "2", "3"],
  ["4", "5", "6"],
  ["7", "8", "9"],
];
const KEY_CLASS = "size-14 rounded-lg bg-surface-2 font-mono text-xl active:scale-[0.98] active:bg-surface-3 motion-reduce:active:scale-100";
const FOCUS_CLASS = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";
const DIGIT_KEY = /^[0-9]$/;

function PasscodeBoxes({ boxes }: { boxes: KeypadBox[] }) {
  return (
    <div className="flex gap-2" aria-hidden>
      {boxes.map((box, index) => (
        <span
          key={index}
          className="flex h-12 w-10 items-center justify-center rounded-md border border-border-strong bg-surface font-mono text-xl"
        >
          {box.digit === null ? "" : box.isMasked ? "•" : box.digit}
        </span>
      ))}
    </div>
  );
}

function DigitKey({ digit, onPress }: { digit: string; onPress: (digit: string) => void }) {
  return (
    <Button type="button" variant="ghost" className={cn(KEY_CLASS, FOCUS_CLASS)} aria-label={`Digit ${digit}`} onClick={() => onPress(digit)}>
      {digit}
    </Button>
  );
}

function InertKey({ symbol, name }: { symbol: string; name: string }) {
  return (
    <Button type="button" variant="ghost" className={KEY_CLASS} aria-label={name} disabled>
      {symbol}
    </Button>
  );
}

export function Keypad({ onSubmit }: { onSubmit: (digits: string) => void }) {
  const keypad = useKeypad(onSubmit);
  const regionRef = useRef<HTMLDivElement>(null);

  useEffect(() => regionRef.current?.focus(), []);

  function handleKeyDown(event: KeyboardEvent) {
    if (DIGIT_KEY.test(event.key)) keypad.pressDigit(event.key);
    else if (event.key === "Backspace") keypad.backspace();
    else if (event.key === "Enter") keypad.submit();
    else return;
    event.preventDefault();
  }

  return (
    <div
      ref={regionRef}
      role="group"
      aria-label="Passcode keypad"
      tabIndex={0}
      onKeyDown={handleKeyDown}
      className={cn("flex flex-col items-center gap-3 rounded-lg border border-border bg-surface p-3", FOCUS_CLASS)}
    >
      <h2 className="text-md font-semibold">Enter the 6-digit code from the text message</h2>
      <PasscodeBoxes boxes={keypad.boxes} />
      <p role="status" aria-live="polite" className="text-sm text-muted-foreground">
        {keypad.enteredCount} of {PASSCODE_LENGTH} digits entered
      </p>
      <div className="grid grid-cols-3 gap-2">
        {KEY_ROWS.flat().map((digit) => (
          <DigitKey key={digit} digit={digit} onPress={keypad.pressDigit} />
        ))}
        <InertKey symbol="*" name="Star key (not used)" />
        <DigitKey digit="0" onPress={keypad.pressDigit} />
        <InertKey symbol="#" name="Pound key (not used)" />
      </div>
      <div className="flex gap-2">
        <Button type="button" variant="outline" size="lg" className={FOCUS_CLASS} onClick={keypad.backspace} disabled={keypad.enteredCount === 0}>
          <Delete aria-hidden />
          Delete
        </Button>
        <Button type="button" size="lg" className={FOCUS_CLASS} onClick={keypad.submit} disabled={!keypad.canSubmit}>
          <Send aria-hidden />
          Send code
        </Button>
      </div>
    </div>
  );
}

export function DtmfSentStatus() {
  return (
    <p role="status" className="flex items-center gap-1.5 text-sm text-success">
      <CircleCheck className="size-4" aria-hidden />
      DTMF sent
    </p>
  );
}
