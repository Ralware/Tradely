import type { Candle, Market } from '../../types/api';

const DAY = 86_400_000;
export const HISTORY_DAYS = 3650;
export const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export const PERFORMANCE_WINDOWS = [
  ['1w', '1 week'], ['1m', '1 month'], ['3m', '3 months'], ['6m', '6 months'],
  ['ytd', 'YTD'], ['1y', '1 year'], ['3y', '3 years'], ['5y', '5 years'], ['all', 'Available history'],
] as const;

type Window = typeof PERFORMANCE_WINDOWS[number][0];

export interface DailyObservation {
  date: string;
  day: number;
  candle: Candle;
}

export function dailyObservations(candles: Candle[]): DailyObservation[] {
  const days = new Map<number, DailyObservation>();
  for (const candle of candles) {
    const date = candle.timestamp.slice(0, 10);
    const day = Date.parse(date + 'T00:00:00Z');
    if (Number.isFinite(day) && Number.isFinite(candle.close) && candle.close > 0) {
      days.set(day, { date, day, candle });
    }
  }
  return [...days.values()].sort((a, b) => a.day - b.day);
}

export function percentChange(end: number, start: number): number {
  return (end / start - 1) * 100;
}

function monthsBefore(day: number, months: number): number {
  const date = new Date(day);
  const year = date.getUTCFullYear();
  const month = date.getUTCMonth() - months;
  const end = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  return Date.UTC(year, month, Math.min(date.getUTCDate(), end));
}

export function historyReturns(observations: DailyObservation[], market: Market) {
  const latest = observations.at(-1);
  const maxLag = market === 'crypto' ? 0 : 6 * DAY;
  const points = new Map<Window, number | null>(PERFORMANCE_WINDOWS.map(([id]) => [id, null]));
  if (observations.length < 2 || !latest) return points;
  const monthOffsets = { '1m': 1, '3m': 3, '6m': 6, '1y': 12, '3y': 36, '5y': 60 };
  const newestFirst = observations.slice().reverse();
  for (const [window] of PERFORMANCE_WINDOWS) {
    const target = window === '1w' ? latest.day - 7 * DAY
      : window === 'ytd' ? Date.UTC(new Date(latest.day).getUTCFullYear(), 0, 0)
      : window === 'all' ? null : monthsBefore(latest.day, monthOffsets[window]);
    const base = target === null ? observations[0] : newestFirst.find(row => row.day <= target);
    if (base && base.day < latest.day && (target === null || target - base.day <= maxLag)) {
      points.set(window, percentChange(latest.candle.close, base.candle.close));
    }
  }
  return points;
}

export interface MonthlyObservation {
  month: number;
  year: number;
  value: number;
}

export function monthlyReturns(observations: DailyObservation[], market: Market, now = Date.now()): MonthlyObservation[] {
  const groups = new Map<number, DailyObservation[]>();
  const maxBoundaryGap = market === 'crypto' ? 0 : 6 * DAY;
  for (const row of observations) {
    const day = new Date(row.day);
    const monthStart = Date.UTC(day.getUTCFullYear(), day.getUTCMonth(), 1);
    const group = groups.get(monthStart);
    if (group) group.push(row);
    else groups.set(monthStart, [row]);
  }
  const results: MonthlyObservation[] = [];
  for (const [monthStart, rows] of groups) {
    const date = new Date(monthStart);
    const year = date.getUTCFullYear();
    const month = date.getUTCMonth();
    const next = Date.UTC(year, month + 1, 1);
    if (next > now) continue;
    const previous = groups.get(Date.UTC(year, month - 1, 1))?.at(-1);
    const end = rows.at(-1);
    if (!previous || !end || rows.length < (market === 'crypto' ? (next - monthStart) / DAY : 14)
      || monthStart - DAY - previous.day > maxBoundaryGap || rows[0].day - monthStart > maxBoundaryGap
      || next - DAY - end.day > maxBoundaryGap) continue;
    results.push({ month, year, value: percentChange(end.candle.close, previous.candle.close) });
  }
  return results;
}

export function pairedCloses(base: DailyObservation[], peer: DailyObservation[]) {
  const peers = new Map(peer.map(row => [row.date, row.candle.close]));
  return base.flatMap(row => {
    const matched = peers.get(row.date);
    return matched === undefined ? [] : [{ date: row.date, base: row.candle.close, peer: matched }];
  });
}

export function returnCorrelation(pairs: ReturnType<typeof pairedCloses>): number | null {
  const returns = pairs.slice(1).map((row, index) => ({
    base: percentChange(row.base, pairs[index].base),
    peer: percentChange(row.peer, pairs[index].peer),
  }));
  if (returns.length < 3) return null;
  const averageBase = returns.reduce((total, row) => total + row.base, 0) / returns.length;
  const averagePeer = returns.reduce((total, row) => total + row.peer, 0) / returns.length;
  let covariance = 0;
  let baseVariance = 0;
  let peerVariance = 0;
  for (const row of returns) {
    const x = row.base - averageBase;
    const y = row.peer - averagePeer;
    covariance += x * y;
    baseVariance += x * x;
    peerVariance += y * y;
  }
  return baseVariance && peerVariance ? Math.max(-1, Math.min(1, covariance / Math.sqrt(baseVariance * peerVariance))) : null;
}
