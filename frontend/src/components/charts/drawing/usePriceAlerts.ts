import { useEffect, useMemo, useRef, useState } from 'react';

export interface PriceAlert {
  id: string;
  instrumentId: string;
  basis: string;
  price: number;
  direction: 'above' | 'below';
  created: number;
  expires?: number;
  triggered?: { at: number; price: number };
}
export type AlertInput = Pick<PriceAlert, 'price' | 'direction' | 'expires'>;
const storageKey = 'tradely.chart-alerts.v1';

function loadAlerts(): PriceAlert[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(storageKey) ?? '[]');
    if (!Array.isArray(value)) return [];
    return value.slice(0, 1000).filter(item => item && typeof item.id === 'string'
      && typeof item.instrumentId === 'string' && typeof item.basis === 'string' && item.basis
      && Number.isFinite(item.price) && Number.isFinite(item.created)
      && (item.direction === 'above' || item.direction === 'below')
      && (item.expires === undefined || Number.isFinite(item.expires))
      && (item.triggered === undefined || (Number.isFinite(item.triggered?.at) && Number.isFinite(item.triggered?.price))));
  } catch { return []; }
}

export function crossedAlert(direction: PriceAlert['direction'], level: number, previous: number, current: number): boolean {
  return direction === 'above' ? previous <= level && current > level : previous >= level && current < level;
}

export function usePriceAlerts({ instrumentId, basis, enabled, price, observation }: {
  instrumentId: string; basis: string; enabled: boolean; price?: number; observation?: string;
}) {
  const [items, setItems] = useState(loadAlerts);
  const [now, setNow] = useState(Date.now);
  const [notice, setNotice] = useState<string>();
  const previous = useRef<{ scope: string; price: number; time: number; received: number } | undefined>(undefined);
  const scope = JSON.stringify([instrumentId, basis]);
  const scoped = useMemo(() => items.filter(item => item.instrumentId === instrumentId && item.basis === basis), [items, instrumentId, basis]);
  const active = useMemo(() => enabled ? scoped.filter(item => !item.triggered && (item.expires === undefined || item.expires > now)) : [],
    [enabled, scoped, now]);
  const lines = useMemo(() => active.map(item => ({ price: item.price, color: item.direction === 'above' ? '#9bbf9b' : '#ecadb5' })), [active]);

  useEffect(() => {
    if (!enabled || !basis || price === undefined) { previous.current = undefined; setNotice(undefined); return; }
    const time = Date.parse(observation ?? '');
    if (!Number.isFinite(time)) return;
    const last = previous.current;
    const received = Date.now();
    if (last?.scope === scope && last.time > time) return;
    previous.current = { scope, price, time, received };
    if (!last || last.scope !== scope || last.price === price) return;
    const crossings = active.filter(item => item.created <= last.received && (item.expires === undefined || item.expires > received)
      && crossedAlert(item.direction, item.price, last.price, price));
    if (!crossings.length) return;
    const ids = new Set(crossings.map(item => item.id));
    setItems(current => current.map(item => ids.has(item.id) && !item.triggered ? { ...item, triggered: { at: received, price } } : item));
    setNotice(crossings.length === 1 ? `Price crossed ${crossings[0].direction} ${crossings[0].price}` : `${crossings.length} price alerts triggered`);
  }, [enabled, basis, price, observation, scope, active]);

  useEffect(() => {
    if (!active.some(item => item.expires !== undefined)) return;
    const expires = Math.min(...active.flatMap(item => item.expires === undefined ? [] : [item.expires]));
    const timer = window.setTimeout(() => setNow(Date.now()), Math.max(20, Math.min(expires - Date.now(), 2_000_000_000)));
    return () => window.clearTimeout(timer);
  }, [active]);
  useEffect(() => {
    try { localStorage.setItem(storageKey, JSON.stringify(items.slice(-1000))); } catch { /* Browser-only history is still available here. */ }
  }, [items]);

  function saveAlert(input: AlertInput, id?: string) {
    if (!enabled || !basis || !instrumentId) return;
    const created = Date.now();
    // Use the latest observed price as the threshold's baseline at creation.
    if (previous.current?.scope === scope) previous.current.received = created;
    const alert = { ...input, id: id ?? crypto.randomUUID(), instrumentId, basis, created };
    setItems(current => [...current.filter(item => item.id !== alert.id).slice(-999), alert]);
    setNow(created);
  }
  return { enabled: enabled && !!basis, scoped, active, lines, now, notice, dismiss: () => setNotice(undefined), saveAlert,
    removeAlert: (id: string) => setItems(current => current.filter(item => item.id !== id)) };
}

export type ChartAlerts = ReturnType<typeof usePriceAlerts>;
