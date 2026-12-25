"use client";

import { useCallback, useState } from "react";
import { isCallInProgress } from "@/features/demo-call/call-controls";
import { useCallSocket } from "@/features/call/use-call-socket";
import { apiPost } from "@/lib/api";
import { getCallSocketBaseUrl } from "@/lib/config";
import { useRingEvents } from "./use-ring-events";

export type SoftphoneView = "waiting" | "incoming" | "call";

const DECLINE_FAILED_MESSAGE = "Couldn't decline the call. Try again.";

type SoftphoneOptions = { customerId: string | null; usesMicrophone: boolean };

export function useSoftphone({ customerId, usesMicrophone }: SoftphoneOptions) {
  const { ring, isListening, clearRing } = useRingEvents(customerId);
  const { connect, ...call } = useCallSocket({ usesMicrophone });
  const [hasLeftCall, setHasLeftCall] = useState(false);
  const [declineFailedTicket, setDeclineFailedTicket] = useState<string | null>(null);

  const answer = useCallback(() => {
    if (!ring) return;
    const socketUrl = `${getCallSocketBaseUrl()}/ws/softphone?ticket=${encodeURIComponent(ring.ticket)}`;
    clearRing();
    setHasLeftCall(false);
    void connect(async () => socketUrl);
  }, [ring, clearRing, connect]);

  const decline = useCallback(async () => {
    if (!ring) return;
    try {
      await apiPost("/softphone/decline", { ticket: ring.ticket });
      clearRing();
    } catch {
      setDeclineFailedTicket(ring.ticket);
    }
  }, [ring, clearRing]);

  const leaveCall = useCallback(() => setHasLeftCall(true), []);

  const declineError = ring && ring.ticket === declineFailedTicket ? DECLINE_FAILED_MESSAGE : null;
  const isInCall = isCallInProgress(call.phase);
  const isShowingFinishedCall = call.phase !== "idle" && !hasLeftCall;
  const view: SoftphoneView = isInCall ? "call" : ring ? "incoming" : isShowingFinishedCall ? "call" : "waiting";

  return { view, ring, isListening, isInCall, call, declineError, answer, decline, leaveCall };
}
