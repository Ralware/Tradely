import { useEffect, useState } from 'react';
import type { Candle } from '../../types/api';
import { formatNumber } from '../../utils/format';
const localStamp = new Intl.DateTimeFormat(undefined, {
  month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit',
});

export function formatRemaining(milliseconds: number): string {
  const seconds = Math.max(0, Math.ceil(milliseconds / 1000));
  const minutes = Math.floor(seconds / 60) % 60;
  const hours = Math.floor(seconds / 3600);
  const days = Math.floor(hours / 24);
  const suffix = [minutes, seconds % 60].map((part) => String(part).padStart(2, '0')).join(':');
  if (days) return `${days}d ${String(hours % 24).padStart(2, '0')}:${suffix}`;
  return hours ? `${String(hours).padStart(2, '0')}:${suffix}` : suffix;
}

const statuses: Record<string, string> = {
  live: 'LIVE',
  delayed: 'DELAYED',
  stale: 'STALE',
  reconnecting: 'RECONNECTING',
  awaiting_confirmation: 'AWAITING CONFIRMATION',
  'provider-dependent': 'PROVIDER OBSERVATION',
};

export function CandleCountdown({
  candle, clockOffset = 0, marketStatus, price, digits, coordinate, timeframe,
}: {
  candle?: Candle | null;
  clockOffset?: number;
  marketStatus?: string;
  price: number | null;
  digits: number;
  coordinate?: number | null;
  timeframe: string;
}) {
  const [now, setNow] = useState(() => Date.now());
  const close = Date.parse(candle?.expected_close_at ?? '');
  const intradayClosed = marketStatus === 'closed' && !['1wk', '1w', '1mo', '1M'].includes(timeframe);
  const active = Number.isFinite(close) && !intradayClosed;
  useEffect(() => {
    if (!active) return;
    const tick = () => setNow(Date.now());
    tick();
    const timer = window.setInterval(tick, 1000);
    document.addEventListener('visibilitychange', tick);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', tick);
    };
  }, [active, close]);
  const remaining = close - (now + clockOffset);
  const observed = Date.parse(candle?.provider_observation_at ?? '');
  const label = marketStatus === 'closed' ? 'MARKET CLOSED'
    : active && remaining <= 0 ? 'AWAITING CONFIRMATION'
    : statuses[candle?.freshness ?? ''] || 'DATA UNAVAILABLE';
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 px-1 pb-1 text-2xs text-terminal-muted">
        <span>{label}</span>
        {active && <span>Closes {localStamp.format(close)}</span>}
        {Number.isFinite(observed) && <span>Observed {localStamp.format(observed)}</span>}
      </div>
      {active && price !== null && (
        <div
          className="pointer-events-none absolute right-0 z-10 grid min-w-12 place-items-center rounded-l bg-terminal-accent px-1 text-2xs font-semibold leading-tight text-white"
          style={{ top: typeof coordinate === 'number' && Number.isFinite(coordinate)
            ? `clamp(22px, ${coordinate + 12}px, calc(100% - 34px))` : 24 }}
          aria-label="Current price and candle close countdown"
        >
          <span className="num">{formatNumber(price, digits)}</span>
          <span className="num" data-testid="candle-countdown">{formatRemaining(remaining)}</span>
        </div>
      )}
    </>
  );
}
