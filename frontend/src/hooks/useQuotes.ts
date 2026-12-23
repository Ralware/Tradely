import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { quoteHub, type QuoteRef } from "../services/quoteHub";
import type { Quote } from "../types/api";

export interface UseQuotesResult {
  quotes: Map<string, Quote>;
  loading: boolean;
  refresh: () => void;
}

const subscribe = (notify: () => void) => quoteHub.subscribe(notify);

// React checks this snapshot after subscribing, including changes between
// render and commit. Other instruments must not invalidate a position form.
export function quoteSnapshot(ids: string[], read = (id: string) => quoteHub.get(id)) {
  let snapshot = new Map<string, Quote>();
  return () => {
    if (ids.some(id => snapshot.get(id) !== read(id))) {
      snapshot = new Map();
      for (const id of ids) {
        const quote = read(id);
        if (quote) snapshot.set(id, quote);
      }
    }
    return snapshot;
  };
}

export function useQuotes(instruments: QuoteRef[]): UseQuotesResult {
  const signature = instruments
    .map((item) => `${item.instrument_id}:${Boolean(item.activePortfolio)}`)
    .sort()
    .join("|");
  const instrumentsRef = useRef(instruments);
  instrumentsRef.current = instruments;

  const read = useMemo(() => quoteSnapshot(instruments.map(item => item.instrument_id)), [instruments]);
  const quotes = useSyncExternalStore(subscribe, read);
  const [timedOut, setTimedOut] = useState(false);

  useEffect(() => {
    const release = quoteHub.retain(instrumentsRef.current);
    return release;
  }, [signature]);

  useEffect(() => {
    if (instruments.length === 0 || quotes.size > 0) {
      return;
    }
    setTimedOut(false);
    const timer = window.setTimeout(() => setTimedOut(true), 1500);
    return () => window.clearTimeout(timer);
  }, [signature, instruments.length, quotes.size]);

  const refresh = useCallback(() => {
    setTimedOut(false);
    quoteHub.refresh(true);
  }, []);

  return {
    quotes,
    loading: instruments.length > 0 && !timedOut && quotes.size === 0,
    refresh,
  };
}
