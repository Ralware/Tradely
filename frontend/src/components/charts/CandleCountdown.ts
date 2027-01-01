import type { Candle } from '../../types/api';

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
