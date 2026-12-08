import { useCallback, useEffect, useRef, useState } from 'react';
import { clearApiCache } from './api';
import { useComp } from './competition';

/**
 * Load data for a screen. Keeps showing the last answer while a new one loads, ignores answers that arrive
 * after a newer request (fast filter taps used to let an old, slower answer overwrite the new one), and
 * `reload` (pull-to-refresh, Retry) skips the shared one-minute cache so it always asks the server.
 */
export function useApi<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const { comp } = useComp(); // switching PL / Champions League reloads every screen's data
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const seq = useRef(0);
  const run = useCallback(async () => {
    const id = ++seq.current;
    setLoading(true);
    setError(null);
    try {
      const r = await fn();
      if (id === seq.current) setData(r);
    } catch (e: any) {
      if (id === seq.current) setError(e?.message ?? 'Something went wrong');
    } finally {
      if (id === seq.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, comp]);
  useEffect(() => {
    run();
    return () => {
      seq.current++; // screen closed or inputs changed: drop any answer still on its way
    };
  }, [run]);
  const reload = useCallback(() => {
    clearApiCache();
    return run();
  }, [run]);
  return { data, error, loading, reload };
}
