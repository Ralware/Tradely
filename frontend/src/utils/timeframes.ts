import type { Market } from '../types/api';

export interface TimeframeOption {
  id: string;
  label: string;
  days: number;
}

export const DEFAULT_PERSISTENT_INTERVALS = ['1h', '2h', '4h', '1d', '1wk', '1mo'] as const;
export const isDefaultInterval = (id: string): boolean => DEFAULT_PERSISTENT_INTERVALS.some((interval) => interval === id);

export function compactTimeframe(id: string): string {
  if (id === '1mo') return '1M';
  if (id === '1wk') return '1W';
  return id.endsWith('m') ? id : id.toUpperCase();
}

const INTERVALS: [string, string, number][] = [
  ['1m', '1 Minute', 5], ['3m', '3 Minutes', 20], ['5m', '5 Minutes', 30],
  ['15m', '15 Minutes', 30], ['30m', '30 Minutes', 30], ['45m', '45 Minutes', 30],
  ['1h', '1 Hour', 365], ['2h', '2 Hours', 365], ['4h', '4 Hours', 365],
  ['6h', '6 Hours', 365], ['8h', '8 Hours', 365], ['12h', '12 Hours', 365],
  ['1d', '1 Day', 3650], ['3d', '3 Days', 3650],
  ['1wk', '1 Week', 1825], ['1mo', '1 Month', 3650],
];
const ALL_TIMEFRAMES = INTERVALS.map(([id, label, days]) => ({ id, label, days }));
const EQUITY_TIMEFRAMES = ALL_TIMEFRAMES.filter(({ id }) => !['6h', '8h', '12h', '3d'].includes(id));

export function canonicalInterval(interval: string): string {
  const trimmed = interval.trim();
  if (trimmed === '1M') return '1mo';
  const normalized = trimmed.toLowerCase();
  return normalized === '1w' ? '1wk' : normalized;
}

export function timeframesFor(market: Market): TimeframeOption[] {
  return market === 'crypto' ? ALL_TIMEFRAMES : EQUITY_TIMEFRAMES;
}

/** Timeframes exposed by the verified provider for one resolved instrument. */
export function timeframesForIntervals(intervals: string[] | null | undefined): TimeframeOption[] {
  if (!intervals || intervals.length === 0) {
    return [];
  }
  const supported = new Set(intervals);
  return ALL_TIMEFRAMES.filter((option) => supported.has(option.id));
}

export function normalizeIntervalForIntervals(
  intervals: string[] | null | undefined,
  interval: string,
): string {
  if (!intervals || intervals.length === 0) {
    return interval;
  }
  const supported = new Set(intervals);
  const normalized = canonicalInterval(interval);
  if (supported.has(normalized)) {
    return normalized;
  }
  if (supported.has('1d')) {
    return '1d';
  }
  return intervals[0];
}

export function defaultDaysFor(interval: string): number {
  return ALL_TIMEFRAMES.find(({ id }) => id === canonicalInterval(interval))?.days ?? 3650;
}

/**
 * Mirrors the backend's `_TAIL_LOOKBACK_DAYS`. The one-second poll only needs
 * the provider tail (latest completed bar + forming bar), not the full chart
 * history, so it asks for a small, interval-aware window.
 */
const POLL_TAIL_LOOKBACK_DAYS: Record<string, number> = {
  '1m': 2,
  '3m': 2,
  '5m': 2,
  '15m': 3,
  '30m': 4,
  '45m': 4,
  '1h': 5,
  '2h': 7,
  '4h': 10,
  '6h': 14,
  '8h': 18,
  '12h': 21,
  '1d': 10,
  '3d': 21,
  '1wk': 42,
  '1w': 42,
  '1mo': 90,
  '1M': 90,
};

/**
 * Poll window in days. The backend requires `days >= 1`. Intraday windows get
 * a five-day floor so a Monday or post-holiday request still reaches the last
 * trading session instead of asking for an empty weekend range (HTTP 502).
 */
export function pollDaysFor(interval: string): number {
  const tail = POLL_TAIL_LOOKBACK_DAYS[interval] ?? 10;
  return Math.max(2, Math.min(3650, Math.max(tail, 5)));
}

export function intervalLabel(interval: string): string {
  const option = ALL_TIMEFRAMES.find((item) => item.id === canonicalInterval(interval));
  return option ? option.label : interval;
}

export function isIntradayInterval(interval: string): boolean {
  return /(?:m|h)$/.test(canonicalInterval(interval));
}

export function exchangeForMarket(market: Market): string {
  if (market === 'crypto') return 'BINANCE';
  if (market === 'global') return 'NASDAQ';
  return 'NSE';
}

/** TradingView chart toolbar interval labels: 1m 15m 1h 2h 4h D W M. */
export function tvInterval(id: string): string {
  if (id === '1d') return 'D';
  if (id === '1wk') return 'W';
  if (id === '1mo') return 'M';
  return compactTimeframe(id);
}
