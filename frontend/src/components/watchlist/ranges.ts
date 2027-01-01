import { HISTORY_DAYS, monthsBefore } from '../analysis/analysisHistory';
import { parseTimestampToEpochSeconds } from '../charts/liveCandleUtils';
import type { Candle, Market } from '../../types/api';

export const ranges = [
  ['1d', '24 hours'], ['1w', '1 week'], ['1m', '1 month'], ['3m', '3 months'],
  ['6m', '6 months'], ['ytd', 'Year to date'], ['1y', '1 year'], ['5y', '5 years'], ['all', 'All time'],
] as const;
export type RangeId = typeof ranges[number][0];
const months = { '1m': 1, '3m': 3, '6m': 6, '1y': 12, '5y': 60 };
const day = 86400000;

export function historyRequest(range: RangeId, supported: string[]) {
  const choices = range === '1d' ? ['5m', '3m', '15m', '1m', '30m', '1h']
    : range === '1w' ? ['30m', '1h', '15m', '5m'] : range === '1m' ? ['1h', '2h', '4h'] : [];
  const interval = [...choices, '1d', '1wk'].find(id => supported.includes(id)) ?? supported[0] ?? '1d';
  // Share the daily cache with the performance figures. Intraday requests
  // include a session buffer across weekends and market holidays.
  const days = interval === '1d' ? HISTORY_DAYS : range === '1d' ? 7 : range === '1w' ? 14
    : range === '1m' ? 35 : HISTORY_DAYS;
  return { interval, days };
}

export function windowStart(range: RangeId, latest: number, market: Market, now: number) {
  if (range === 'all') return -Infinity;
  if (range === 'ytd') return Date.UTC(new Date(now).getUTCFullYear(), 0, 1);
  if (range === '1d') return market === 'crypto' ? latest - day : Math.floor(latest / day) * day;
  if (range === '1w') return latest - 7 * day;
  return monthsBefore(latest, months[range]);
}

export function closingPrices(rows: Candle[], forming: Candle | null | undefined, range: RangeId, market: Market) {
  // useChartCandles already reconciles, validates and orders finalized rows.
  const prices = new Map<number, number>();
  for (const row of forming ? [...rows, forming] : rows) {
    const time = parseTimestampToEpochSeconds(row.timestamp);
    if (time !== null && Number.isFinite(row.close)) prices.set(time, row.close);
  }
  const points = Array.from(prices, ([time, value]) => ({ time, value })).sort((a,b) => a.time - b.time);
  const last = points.at(-1);
  if (!last) return [];
  const start = windowStart(range, last.time * 1000, market, Date.now());
  return points.filter(point => point.time * 1000 >= start);
}
