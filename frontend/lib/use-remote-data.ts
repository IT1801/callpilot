"use client";

import { useCallback, useEffect, useState } from "react";

export type RemoteData<T> = {
  data: T | null;
  error: Error | null;
  isLoading: boolean;
  reload: () => void;
};

export function useRemoteData<T>(load: () => Promise<T>): RemoteData<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [reloadCount, setReloadCount] = useState(0);

  useEffect(() => {
    let isCurrent = true;
    load()
      .then((loaded) => {
        if (!isCurrent) return;
        setData(loaded);
        setError(null);
      })
      .catch((failure: Error) => {
        if (isCurrent) setError(failure);
      })
      .finally(() => {
        if (isCurrent) setIsLoading(false);
      });
    return () => {
      isCurrent = false;
    };
  }, [load, reloadCount]);

  const reload = useCallback(() => setReloadCount((count) => count + 1), []);
  return { data, error, isLoading, reload };
}
