"use client";

import { useCallback, useEffect, useState } from "react";

export type Ring = { ticket: string; caller: string };

type RingSnapshot = Ring & { customerId: string };

export function useRingEvents(customerId: string | null) {
  const [snapshot, setSnapshot] = useState<RingSnapshot | null>(null);
  const [isListening, setIsListening] = useState(false);

  useEffect(() => {
    if (!customerId) return;
    const source = new EventSource(`/api/softphone/events?customerId=${encodeURIComponent(customerId)}`);
    source.onopen = () => setIsListening(true);
    source.onerror = () => setIsListening(false);
    source.addEventListener("ringing", (message) => {
      const { ticket, caller } = JSON.parse((message as MessageEvent<string>).data) as Ring;
      setSnapshot({ customerId, ticket, caller });
    });
    source.addEventListener("ring_ended", () => setSnapshot(null));
    return () => {
      source.close();
      setIsListening(false);
      setSnapshot(null);
    };
  }, [customerId]);

  const clearRing = useCallback(() => setSnapshot(null), []);
  const ring = snapshot?.customerId === customerId ? snapshot : null;
  return { ring, isListening: customerId !== null && isListening, clearRing };
}
