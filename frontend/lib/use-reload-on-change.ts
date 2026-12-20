"use client";

import { useEffect, useRef } from "react";

export function useReloadOnChange(token: number, reload: () => void) {
  const tokenAtMount = useRef(token);
  useEffect(() => {
    if (token !== tokenAtMount.current) reload();
  }, [token, reload]);
}
