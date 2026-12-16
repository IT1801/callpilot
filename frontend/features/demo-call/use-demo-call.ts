"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { TranscriptLine } from "@/components/transcript";
import { apiPost } from "@/lib/api";
import { startMicrophone } from "@/lib/audio/microphone";
import { getCallSocketBaseUrl } from "@/lib/config";
import { connectDemoCall, type DemoCallHandle } from "./demo-call-client";
import type { CallPhase } from "./call-controls";

const START_FAILED_MESSAGE = "Couldn't start the call. Check the microphone permission and try again.";

type Ticket = { ticket: string };

export type DemoCall = {
  phase: CallPhase;
  transcript: TranscriptLine[];
  errorMessage: string | null;
  start: (customerId: string) => Promise<void>;
  hangUp: () => void;
  sendFakeUtterance: (text: string) => void;
};

export function useDemoCall({ usesMicrophone }: { usesMicrophone: boolean }): DemoCall {
  const [phase, setPhase] = useState<CallPhase>("idle");
  const [transcript, setTranscript] = useState<TranscriptLine[]>([]);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const handleRef = useRef<DemoCallHandle | null>(null);

  useEffect(() => () => handleRef.current?.hangUp(), []);

  const start = useCallback(
    async (customerId: string) => {
      setPhase("connecting");
      setTranscript([]);
      setErrorMessage(null);
      try {
        const { ticket } = await apiPost<Ticket>("/demo/tickets", { customerId });
        handleRef.current = await connectDemoCall({
          socketUrl: `${getCallSocketBaseUrl()}/ws/demo-call?ticket=${encodeURIComponent(ticket)}`,
          createSocket: (url) => new WebSocket(url),
          createAudioContext: () => new AudioContext(),
          startMicrophone: usesMicrophone ? startMicrophone : null,
          onTranscript: (line) => setTranscript((lines) => [...lines, line]),
          onClosed: () => setPhase((current) => (current === "error" ? current : "ended")),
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

  return { phase, transcript, errorMessage, start, hangUp, sendFakeUtterance };
}
