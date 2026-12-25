"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { TranscriptLine } from "@/components/transcript";
import type { Tier } from "@/lib/api-schemas";
import { startMicrophone } from "@/lib/audio/microphone";
import { connectCall, type CallHandle } from "./call-client";

const START_FAILED_MESSAGE = "Couldn't start the call. Check the microphone permission and try again.";

export type CallPhase = "idle" | "connecting" | "live" | "ended" | "error";

export type CallState = { tier: Tier; awaitingPasscode: boolean };

export type CallSocket = {
  phase: CallPhase;
  transcript: TranscriptLine[];
  errorMessage: string | null;
  callState: CallState | null;
  hasSentDtmf: boolean;
  connect: (resolveSocketUrl: () => Promise<string>) => Promise<void>;
  hangUp: () => void;
  sendFakeUtterance: (text: string) => void;
  sendDtmf: (digits: string) => void;
};

export function useCallSocket({ usesMicrophone }: { usesMicrophone: boolean }): CallSocket {
  const [phase, setPhase] = useState<CallPhase>("idle");
  const [transcript, setTranscript] = useState<TranscriptLine[]>([]);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [callState, setCallState] = useState<CallState | null>(null);
  const [hasSentDtmf, setHasSentDtmf] = useState(false);
  const handleRef = useRef<CallHandle | null>(null);
  const wasAwaitingPasscodeRef = useRef(false);

  useEffect(() => () => handleRef.current?.hangUp(), []);

  const connect = useCallback(
    async (resolveSocketUrl: () => Promise<string>) => {
      setPhase("connecting");
      setTranscript([]);
      setErrorMessage(null);
      setCallState(null);
      setHasSentDtmf(false);
      wasAwaitingPasscodeRef.current = false;
      try {
        const socketUrl = await resolveSocketUrl();
        handleRef.current = await connectCall({
          socketUrl,
          createSocket: (url) => new WebSocket(url),
          createAudioContext: () => new AudioContext(),
          startMicrophone: usesMicrophone ? startMicrophone : null,
          onTranscript: (line) => setTranscript((lines) => [...lines, line]),
          onCallState: (next) => {
            // A keypad shown again (after a new code is sent) starts fresh, so the
            // "DTMF sent" line from the earlier code does not linger beside it.
            if (next.awaitingPasscode && !wasAwaitingPasscodeRef.current) setHasSentDtmf(false);
            wasAwaitingPasscodeRef.current = next.awaitingPasscode;
            setCallState(next);
          },
          onClosed: () => {
            setCallState((current) => current && { ...current, awaitingPasscode: false });
            setPhase((current) => (current === "error" ? current : "ended"));
          },
        });
        setPhase("live");
      } catch {
        handleRef.current = null;
        setErrorMessage(START_FAILED_MESSAGE);
        setPhase("error");
      }
    },
    [usesMicrophone],
  );

  const hangUp = useCallback(() => handleRef.current?.hangUp(), []);
  const sendFakeUtterance = useCallback((text: string) => handleRef.current?.sendFakeUtterance(text), []);

  const sendDtmf = useCallback((digits: string) => {
    handleRef.current?.sendDtmf(digits);
    setHasSentDtmf(true);
  }, []);

  return { phase, transcript, errorMessage, callState, hasSentDtmf, connect, hangUp, sendFakeUtterance, sendDtmf };
}
