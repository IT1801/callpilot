"use client";

import { OctagonX } from "lucide-react";
import { useEffect, useRef } from "react";
import { Button } from "@/components/ui/button";
import type { EscalationDetail } from "@/lib/api-schemas";
import { getAcceptAvailability } from "./accept-availability";
import { isTakeoverInProgress } from "./takeover-state";
import type { TakeoverController } from "./use-takeover";
import { useAcceptShortcut } from "./use-accept-shortcut";

const REASON_ID = "takeover-reason";

function useFocusWhenReturned(shouldFocus: boolean) {
  const buttonRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (shouldFocus) buttonRef.current?.focus();
  }, [shouldFocus]);
  return buttonRef;
}

type AcceptFooterProps = { escalation: EscalationDetail; takeover: TakeoverController };

export function AcceptFooter({ escalation, takeover }: AcceptFooterProps) {
  const { state } = takeover;
  const { canAccept, reason } = getAcceptAvailability(escalation, {
    startingEscalationId: state.startingEscalationId,
    isInTakeover: isTakeoverInProgress(state),
  });
  const failure = state.startFailure?.escalationId === escalation.id ? state.startFailure.message : null;
  const buttonRef = useFocusWhenReturned(state.returnedEscalationId === escalation.id);
  const accept = () => void takeover.start(escalation.id);
  useAcceptShortcut(canAccept, accept);

  return (
    <footer className="sticky bottom-0 flex flex-wrap items-center gap-3 border-t border-border bg-surface p-3">
      <Button
        ref={buttonRef}
        disabled={!canAccept}
        onClick={accept}
        aria-label="Accept and take over"
        aria-describedby={REASON_ID}
        aria-keyshortcuts="A"
      >
        Accept and take over
        <kbd aria-hidden className="rounded-sm border border-primary-foreground/40 px-1 font-mono text-2xs">
          A
        </kbd>
      </Button>
      <p id={REASON_ID} className="text-sm text-muted-foreground">
        {reason}
      </p>
      {failure && failure !== reason ? (
        <p role="alert" className="flex basis-full items-start gap-1.5 text-sm text-danger">
          <OctagonX className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          {failure}
        </p>
      ) : null}
    </footer>
  );
}
