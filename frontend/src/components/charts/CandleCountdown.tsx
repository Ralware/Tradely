import { useEffect, useState } from 'react';
import type { Candle } from '../../types/api';
import { formatNumber } from '../../utils/format';
import { Select } from '../common/Select';

const timezones = [{ value: 'exchange', label: 'Exchange' }, { value: 'utc', label: 'UTC' },
  { value: 'ist', label: 'IST' }, { value: 'local', label: 'Local' }];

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
  candle, clockOffset = 0, marketStatus, exchangeTimezone = 'UTC', price, digits, coordinate, timeframe,
}: {
  candle?: Candle | null;
  clockOffset?: number;
  marketStatus?: string;
  exchangeTimezone?: string;
  price: number | null;
  digits: number;
  coordinate?: number | null;
  timeframe: string;
}) {
  const [now, setNow] = useState(() => Date.now());
  const [timezone, setTimezone] = useState(() => localStorage.getItem('tradely.candle-timezone') || 'exchange');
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
  const timeZone = timezone === 'exchange' ? exchangeTimezone
    : timezone === 'ist' ? 'Asia/Kolkata' : timezone === 'utc' ? 'UTC' : undefined;
  const formatDate = (timestamp: number) => new Intl.DateTimeFormat(undefined, {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit',
    timeZoneName: 'short', timeZone,
  }).format(timestamp);
  const label = marketStatus === 'closed' ? 'MARKET CLOSED'
    : active && remaining <= 0 ? 'AWAITING CONFIRMATION'
    : statuses[candle?.freshness ?? ''] || 'DATA UNAVAILABLE';
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 px-1 pb-1 text-2xs text-terminal-muted">
        <span>{label}</span>
        {active && <span>Closes {formatDate(close)}</span>}
        {candle?.provider_observation_at && <span>Observed {formatDate(Date.parse(candle.provider_observation_at))}</span>}
        {active && (
          <Select
            aria-label="Candle close timezone"
            className="!min-h-0 !py-0.5 !px-1 text-2xs"
            menuMinWidth={112}
            value={timezone}
            options={timezones}
            onChange={(event) => {
              const value = event.target.value;
              localStorage.setItem('tradely.candle-timezone', value);
              setTimezone(value);
            }}
          />
        )}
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
