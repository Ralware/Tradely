import { describe, expect, it } from 'vitest';
import type { Candle } from '../../types/api';
import { closingPrices, historyRequest, windowStart } from './ranges';

const candle = (timestamp: string, close: number): Candle =>
  ({ timestamp, close, high: close, low: close, open: close, volume: null });

describe('Watchlist history', () => {
  it('keeps the API coverage separate from the visible calendar window', () => {
    expect(historyRequest('1d', ['1h', '15m', '1d']).interval).toBe('15m');
    expect(historyRequest('all', ['1h', '1d'])).toEqual({ interval: '1d', days: 3650 });
    const march = Date.UTC(2024, 2, 31);
    expect(windowStart('1m', march, 'crypto', march)).toBe(Date.UTC(2024, 1, 29));
    expect(windowStart('ytd', march, 'global', Date.UTC(2025, 0, 1))).toBe(Date.UTC(2025, 0, 1));
  });

  it('orders observations, skips bad values and replaces a repeated forming time', () => {
    const a = candle('2026-02-04T10:00:00Z', 1);
    const b = candle('2026-02-04T11:00:00Z', 2);
    const points = closingPrices([b, a, candle('invalid', 9), candle('2026-02-04T09:00:00Z', NaN)],
      { ...b, close: 3 }, '1d', 'crypto');
    expect(points.map(p => p.value)).toEqual([1, 3]);
  });

  it('shows the last equity session across a closed weekend without filling gaps', () => {
    const rows = [candle('2026-02-05T19:00:00Z', 1), candle('2026-02-06T15:00:00Z', 2),
      candle('2026-02-06T18:00:00Z', 3)];
    expect(closingPrices(rows, null, '1d', 'global').map(p => p.value)).toEqual([2, 3]);
    expect(closingPrices(rows, null, '1d', 'crypto')).toHaveLength(3);
  });
});
