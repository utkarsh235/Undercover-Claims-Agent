import { useCallback, useEffect, useRef, useState } from "react";
import { errorMessage } from "./format";

export const POLL_MS = 2000;

// load must be stable between renders (a module function or a useCallback).
// An intervalMs of null loads once. A poll is skipped while the last one is
// still loading, and a reply that arrives after unmounting is dropped, so a
// slow backend never shows stale data or piles up requests.
export function usePoll<T>(
  load: () => Promise<T>,
  intervalMs: number | null = POLL_MS,
) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<string>();
  const generation = useRef(0);
  const loading = useRef(false);

  const refresh = useCallback(() => {
    const current = generation.current;
    loading.current = true;
    load()
      .then(
        (value) => {
          if (current !== generation.current) return;
          setData(value);
          setError(undefined);
        },
        (reason: unknown) => {
          if (current === generation.current) setError(errorMessage(reason));
        },
      )
      .finally(() => {
        if (current === generation.current) loading.current = false;
      });
  }, [load]);

  useEffect(() => {
    refresh();
    const timer =
      intervalMs === null
        ? undefined
        : setInterval(() => {
            if (!loading.current) refresh();
          }, intervalMs);
    return () => {
      generation.current += 1;
      clearInterval(timer);
    };
  }, [refresh, intervalMs]);

  return { data, error, refresh };
}
