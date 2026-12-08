import { useFocusEffect } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { useComp } from './competition';

/** True while this screen is the one on show (tabs stay mounted in the background). */
export function useScreenFocused() {
  const [focused, setFocused] = useState(false);
  useFocusEffect(
    useCallback(() => {
      setFocused(true);
      return () => setFocused(false);
    }, []),
  );
  return focused;
}

/**
 * Fetch now, then again after the delay the server asks for, but only while the
 * screen is on show. Saves data and battery, and keeps the free feeds happy.
 */
export function usePoll<T extends { poll_seconds?: number }>(fn: () => Promise<T>, deps: unknown[] = [], fallback = 60) {
  const { comp } = useComp(); // switching PL / Champions League starts again with the other competition
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [updated, setUpdated] = useState<Date | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const alive = useRef(false);

  const tick = useCallback(async () => {
    if (timer.current) clearTimeout(timer.current);
    let wait = fallback;
    try {
      const r = await fn();
      if (!alive.current) return;
      setData(r);
      setError(null);
      setUpdated(new Date());
      wait = r.poll_seconds ?? fallback;
    } catch (e: any) {
      if (!alive.current) return;
      setError(e?.message ?? 'Something went wrong');
    } finally {
      if (alive.current) {
        setLoading(false);
        timer.current = setTimeout(tick, Math.max(15, wait) * 1000);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, comp]);

  useFocusEffect(
    useCallback(() => {
      alive.current = true;
      tick();
      return () => {
        alive.current = false;
        if (timer.current) clearTimeout(timer.current);
      };
    }, [tick]),
  );

  return { data, error, loading, updated, reload: tick };
}
