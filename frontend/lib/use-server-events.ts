"use client";

import { useEffect, useRef, useState } from "react";

export type ServerEvent = { type: string; callId: string };

const EVENT_TYPES = ["call.updated", "turn.added", "turn.timed"];

export function useServerEvents(onEvent: (event: ServerEvent) => void): { isConnected: boolean } {
  const [isConnected, setIsConnected] = useState(false);
  const latestHandler = useRef(onEvent);

  useEffect(() => {
    latestHandler.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    const source = new EventSource("/api/events");
    source.onopen = () => setIsConnected(true);
    source.onerror = () => setIsConnected(false);
    for (const type of EVENT_TYPES) {
      source.addEventListener(type, (message) => {
        latestHandler.current(JSON.parse((message as MessageEvent<string>).data));
      });
    }
    return () => source.close();
  }, []);

  return { isConnected };
}
