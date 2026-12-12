import { useEffect, useState } from 'react';
import type { Candle } from '../../types/api';

const localStamp = new Intl.DateTimeFormat(undefined, {
  month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
});

export function formatRemaining(milliseconds: number): string {
  const seconds = Number.isFinite(milliseconds) ? Math.max(0, Math.ceil(milliseconds / 1000)) : 0;
  const minutes = Math.floor(seconds / 60) % 60;
  const hours = Math.floor(seconds / 3600);
  const days = Math.floor(hours / 24);
  const pad = (value: number) => String(value).padStart(2, '0');
  const suffix = pad(minutes) + ':' + pad(seconds % 60);
  if (days) return days + 'd ' + pad(hours % 24) + ':' + suffix;
  return hours ? pad(hours) + ':' + suffix : suffix;
}

export function countdownClose(candle?: Candle | null, marketStatus?: string): number | null {
  const close = Date.parse(candle?.expected_close_at ?? '');
  const open = Date.parse(candle?.timestamp ?? '');
  if (!Number.isFinite(close) || !Number.isFinite(open) || close <= open
    || marketStatus === 'closed' || marketStatus === 'unavailable') return null;
  return close;
}

export function remainingAt(close: number, now: number, offset?: number): number {
  return close - (now + (Number.isFinite(offset) ? offset! : 0));
}

export function CandleObservation({ candle, clockOffset, marketStatus, children }: {
  candle?: Candle | null;
  clockOffset?: number;
  marketStatus?: string;
  children?: React.ReactNode;
}) {
  const close = countdownClose(candle, marketStatus);
  const synchronizedClose = Number.isFinite(clockOffset) ? close : null;
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (synchronizedClose === null) return;
    let timer: number | undefined;
    const refresh = () => {
      const tick = Date.now();
      setNow(tick);
      const remaining = remainingAt(synchronizedClose, tick, clockOffset);
      if (remaining > 0) timer = window.setTimeout(refresh, Math.min(2_147_483_647, remaining));
    };
    refresh();
    return () => window.clearTimeout(timer);
  }, [synchronizedClose, clockOffset]);
  const observed = Date.parse(candle?.provider_observation_at ?? '');
  const remaining = synchronizedClose === null ? null : remainingAt(synchronizedClose, now, clockOffset);
  const status = marketStatus === 'closed' ? 'Market closed' : remaining !== null && remaining <= 0
    ? 'Awaiting confirmation' : candle?.freshness?.replaceAll('_', ' ') ?? marketStatus?.replaceAll('_', ' ');
  return <div className="chart-observation num flex h-5 shrink-0 items-center gap-2 overflow-x-auto whitespace-nowrap px-1 text-2xs text-terminal-muted">
    {status && <span>{status}</span>}
    {close !== null && <span>Closes {localStamp.format(close)}</span>}
    {Number.isFinite(observed) && <span>Observed {localStamp.format(observed)}</span>}
    {children}
  </div>;
}
