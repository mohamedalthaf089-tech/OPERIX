import { useCallback, useEffect, useRef, useState } from 'react';
import { apiRequest } from './api';

/**
 * Loads data from the backend: at first, again when the address changes (another filter), and again when
 * refreshTrigger changes (a live update). What was loaded before stays on screen in the meantime.
 * Without an address it loads nothing, for data that this person isn't allowed to see.
 *
 * Answers can arrive in a different order than they were asked for. One is only used if it is for the current
 * address and nothing newer has been used already.
 */
export function useData<T>(address: string | null, refreshTrigger: number) {
  const [loaded, setLoaded] = useState<{ address: string; data: T } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(address !== null);
  const requests = useRef({ address, newest: 0, used: 0 });

  const reload = useCallback(async () => {
    const all = requests.current;
    const askedFor = all.address;
    if (askedFor === null) return;
    const mine = ++all.newest;
    const isUseful = () => {
      if (askedFor !== all.address || mine < all.used) return false;
      all.used = mine;
      return true;
    };
    setLoading(true);
    try {
      const data = await apiRequest<T>(askedFor);
      if (isUseful()) {
        setLoaded({ address: askedFor, data });
        setError(null);
      }
    } catch (err) {
      if (isUseful()) setError(err instanceof Error ? err.message : 'Failed to load the data');
    }
    if (mine === all.newest) setLoading(false);
  }, []);

  useEffect(() => {
    requests.current.address = address;
    reload();
  }, [address, refreshTrigger, reload]);

  return {
    data: loaded?.data ?? null,
    /** False while the screen still shows the answer for an earlier address. */
    isCurrent: loaded?.address === address,
    error,
    loading,
    reload,
  };
}

/** Runs one save at a time, so that a double click doesn't save twice. Buttons should be off while `saving`. */
export function useSaving() {
  const running = useRef(false);
  const [saving, setSaving] = useState(false);

  const runSave = async (save: () => Promise<void>) => {
    if (running.current) return;
    running.current = true;
    setSaving(true);
    try {
      await save();
    } finally {
      running.current = false;
      setSaving(false);
    }
  };

  return { saving, runSave };
}
