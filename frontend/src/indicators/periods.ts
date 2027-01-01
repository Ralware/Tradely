import type { Market } from '../types/api';
import { intervalSecondsFor } from '../components/charts/candleReconcile';

const us = { timezone: 'America/New_York', open: 9.5 * 3600 };
const india = { timezone: 'Asia/Kolkata', open: 9.25 * 3600 };
const continuous = { timezone: 'UTC', open: 0 };
const venues: Record<string, { timezone: string; open: number; split?: boolean }> = {
  NASDAQ: us, NYSE: us, AMEX: us, NYSEARCA: us, NSE: india, BSE: india,
  LSE: { timezone: 'Europe/London', open: 8 * 3600 },
  TSX: { timezone: 'America/Toronto', open: 9.5 * 3600 },
  XETRA: { timezone: 'Europe/Berlin', open: 9 * 3600 },
  TSE: { timezone: 'Asia/Tokyo', open: 9 * 3600, split: true },
  HKEX: { timezone: 'Asia/Hong_Kong', open: 9.5 * 3600, split: true },
  ASX: { timezone: 'Australia/Sydney', open: 10 * 3600 },
};
const clocks = new Map<string, Intl.DateTimeFormat>();

export function exchangeClock(market?: Market, exchange?: string) {
  if (market === 'crypto') return continuous;
  return venues[exchange ?? ''] ?? (market === 'india' ? india : market === 'global' ? us : continuous);
}

function duration(interval: string): number {
  return interval === '1mo' ? 31 * 86400 : intervalSecondsFor(interval) ?? 86400;
}

export function periodKey(time: number, interval: string, chartInterval: string, market?: Market, exchange?: string): number {
  const session = exchangeClock(market, exchange);
  const date = new Date(time * 1000);
  const parts = { year: date.getUTCFullYear(), month: date.getUTCMonth() + 1, day: date.getUTCDate(),
    hour: date.getUTCHours(), minute: date.getUTCMinutes() };
  if (session.timezone !== 'UTC' && duration(chartInterval) < 86400) {
    let clock = clocks.get(session.timezone);
    if (!clock) {
      clock = new Intl.DateTimeFormat('en-CA', {
        timeZone: session.timezone, year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
      });
      clocks.set(session.timezone, clock);
    }
    for (const part of clock.formatToParts(date)) {
      if (part.type in parts) parts[part.type as keyof typeof parts] = Number(part.value);
    }
  }
  const day = Date.UTC(parts.year, parts.month - 1, parts.day) / 86400000;
  if (interval === '1mo') return Date.UTC(parts.year, parts.month - 1, 1) / 1000;
  if (interval === '1d') return day * 86400;
  if (interval === '3d') return Math.floor(day / 3) * 3 * 86400;
  if (interval === '1wk' || interval === '1w') return (day - ((day + 3) % 7)) * 86400;
  const seconds = duration(interval);
  const local = parts.hour * 3600 + parts.minute * 60;
  return day * 86400 + session.open + Math.floor((local - session.open) / seconds) * seconds;
}

export function supportsGapTimeframe(gapFrame: string, chartFrame: string, market?: Market, exchange?: string): boolean {
  if (gapFrame === 'Chart timeframe' || gapFrame === chartFrame) return true;
  if (gapFrame !== '1mo' && intervalSecondsFor(gapFrame) === null) return false;
  const gap = duration(gapFrame);
  const chart = duration(chartFrame);
  if (gap < chart || (chart >= 86400 && chartFrame !== '1d')) return false;
  if (gap < 86400 && market !== 'crypto' && exchange && (!venues[exchange] || venues[exchange].split)) return false;
  return gap >= 86400 || gap % chart === 0;
}

export function knownPeriodClose(key: number, interval: string, market?: Market): number | null {
  if (market !== 'crypto') return null;
  if (interval === '1mo') {
    const month = new Date(key * 1000);
    return Date.UTC(month.getUTCFullYear(), month.getUTCMonth() + 1, 1) / 1000;
  }
  return key + duration(interval);
}

export function closesIntradayBucket(open: number, close: number, target: string, frame: string, market?: Market, exchange?: string): boolean {
  if (market === 'crypto' || !Number.isFinite(close) || close <= open || duration(target) >= 86400) return false;
  return close - open < duration(frame) || periodKey(open, target, frame, market, exchange) !== periodKey(close, target, frame, market, exchange);
}
