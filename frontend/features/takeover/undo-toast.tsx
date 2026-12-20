import { Undo2 } from "lucide-react";
import { useLayoutEffect, useRef } from "react";
import { Button } from "@/components/ui/button";

const MS_PER_SECOND = 1000;

export function undoSecondsLeft(deadlineMs: number, nowMs: number): number {
  return Math.max(0, Math.ceil((deadlineMs - nowMs) / MS_PER_SECOND));
}

type UndoToastProps = {
  customerName: string;
  deadlineMs: number;
  nowMs: number;
  onUndo: () => void;
  onFocusLost?: () => void;
};

function useRestoreFocusOnUnmount(onFocusLost?: () => void) {
  const groupRef = useRef<HTMLDivElement>(null);
  const onFocusLostRef = useRef(onFocusLost);
  useLayoutEffect(() => {
    onFocusLostRef.current = onFocusLost;
  });
  useLayoutEffect(() => {
    const group = groupRef.current;
    return () => {
      if (group?.contains(document.activeElement)) onFocusLostRef.current?.();
    };
  }, []);
  return groupRef;
}

type ToastBodyProps = Omit<UndoToastProps, "deadlineMs" | "nowMs"> & { secondsLeft: number };

function ToastBody({ customerName, secondsLeft, onUndo, onFocusLost }: ToastBodyProps) {
  const groupRef = useRestoreFocusOnUnmount(onFocusLost);
  return (
    <div
      ref={groupRef}
      role="group"
      aria-label="Takeover confirmation"
      className="fixed top-16 right-6 z-50 flex items-center gap-3 rounded-xl border border-border bg-surface p-3 text-sm shadow-[var(--shadow-pop)]"
    >
      <span>
        You took over the call with {customerName}.{" "}
        <span className="tabular-nums">Undo available for {secondsLeft}s.</span>
      </span>
      <Button variant="outline" onClick={onUndo}>
        <Undo2 aria-hidden />
        Undo
      </Button>
    </div>
  );
}

export function UndoToast({ deadlineMs, nowMs, ...toast }: UndoToastProps) {
  const secondsLeft = undoSecondsLeft(deadlineMs, nowMs);
  if (secondsLeft === 0) return null;
  return <ToastBody secondsLeft={secondsLeft} {...toast} />;
}
