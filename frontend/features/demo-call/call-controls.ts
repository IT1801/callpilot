export type CallPhase = "idle" | "connecting" | "live" | "ended" | "error";

export type CallControls = {
  canStart: boolean;
  startBlockedReason: string | null;
  selectorLockedReason: string | null;
};

export const NO_CUSTOMER_REASON = "Choose who is calling before you start the call.";
export const CALL_IN_PROGRESS_REASON = "A call is in progress.";
export const SELECTOR_LOCKED_REASON = "Can't change who is calling during a call. Hang up first.";

export function isCallInProgress(phase: CallPhase): boolean {
  return phase === "connecting" || phase === "live";
}

export function getCallControls(customerId: string | null, phase: CallPhase): CallControls {
  const inProgress = isCallInProgress(phase);
  const startBlockedReason = inProgress ? CALL_IN_PROGRESS_REASON : customerId ? null : NO_CUSTOMER_REASON;
  return {
    canStart: startBlockedReason === null,
    startBlockedReason,
    selectorLockedReason: inProgress ? SELECTOR_LOCKED_REASON : null,
  };
}
