"use client";

import { useEffect, useState } from "react";

const ONE_SECOND_MS = 1000;

export function useNow(isTicking: boolean): number {
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    if (!isTicking) return;
    const timer = setInterval(() => setNowMs(Date.now()), ONE_SECOND_MS);
    return () => clearInterval(timer);
  }, [isTicking]);

  return nowMs;
}
