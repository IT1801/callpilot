"use client";

import { useEffect, useState } from "react";
import { ApiError, apiGet } from "@/lib/api";
import type { OutboxMessage } from "@/lib/api-schemas";

const POLL_INTERVAL_MS = 2000;

export type DevOutbox = { isAvailable: boolean; messages: OutboxMessage[] };

type Snapshot = { customerId: string; messages: OutboxMessage[] };

const loadOutbox = (customerId: string) =>
  apiGet<OutboxMessage[]>(`/dev/outbox?customerId=${encodeURIComponent(customerId)}`);

export function useDevOutbox(customerId: string | null, isCallLive: boolean): DevOutbox {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [isAvailable, setIsAvailable] = useState(true);

  useEffect(() => {
    if (!customerId || !isAvailable) return;
    let isCurrent = true;
    const refresh = async () => {
      try {
        const messages = await loadOutbox(customerId);
        if (isCurrent) setSnapshot({ customerId, messages });
      } catch (failure) {
        if (isCurrent && failure instanceof ApiError && failure.status === 404) setIsAvailable(false);
      }
    };
    void refresh();
    const timer = isCallLive ? setInterval(refresh, POLL_INTERVAL_MS) : null;
    return () => {
      isCurrent = false;
      if (timer) clearInterval(timer);
    };
  }, [customerId, isCallLive, isAvailable]);

  const messages = snapshot?.customerId === customerId ? snapshot.messages : [];
  return { isAvailable, messages };
}
