import { describe, expect, it } from 'vitest';
import type { Candle } from '../../types/api';
import { dailyObservations, historyReturns, monthlyReturns, pairedCloses, percentChange, returnCorrelation } from './analysisHistory';

function candle(day: string, close: number): Candle {
  return { timestamp: day + 'T00:00:00Z', open: close, high: close, low: close, close, volume: null };
}

describe('Analytics historical returns', () => {
  it('uses calendar-month windows, completed year-end sessions and available history', () => {
    const observations = dailyObservations([
      candle('2025-02-05', 60), candle('2025-12-31', 80), candle('2026-01-27', 90),
      candle('2026-02-21', 95), candle('2026-02-26', 110), candle('2026-02-28', 120),
    ]);
    const equity = historyReturns(observations, 'global');
    const crypto = historyReturns(observations, 'crypto');
    expect(equity.get('1m')).toBeCloseTo(100 / 3);
    expect(equity.get('1w')).toBeCloseTo(percentChange(120, 95));
    expect(equity.get('ytd')).toBeCloseTo(50);
    expect(equity.get('1y')).toBeNull();
    expect(equity.get('all')).toBeCloseTo(100);
    expect(crypto.get('1m')).toBeNull();
    expect(crypto.get('1w')).toBeCloseTo(percentChange(120, 95));
  });

  it('skips incomplete months and cannot fill a missing crypto session', () => {
    const february = Array.from({ length: 28 }, (_, index) =>
      candle('2026-02-' + String(index + 1).padStart(2, '0'), 101 + index));
    const now = Date.parse('2026-03-14T15:00:00Z');
    const prior = candle('2026-01-31', 100);
    const current = candle('2026-03-01', 150);
    const full = dailyObservations([current, ...february, prior]);
    expect(monthlyReturns(full, 'crypto', now)).toEqual([{ year: 2026, month: 1, value: expect.closeTo(28) }]);
    expect(monthlyReturns(dailyObservations([prior, ...february.slice(1), current]), 'crypto', now)).toEqual([]);
  });

  it('aligns close series by the same session date and correlates relative changes', () => {
    const base = dailyObservations([candle('2026-01-01', 100), candle('2026-01-02', 110),
      candle('2026-01-03', 94), candle('2026-01-04', 99), candle('2026-01-05', 121)]);
    const peer = dailyObservations([candle('2026-01-02', 220), candle('2026-01-03', 188),
      candle('2026-01-04', 198), candle('2026-01-05', 242), candle('2026-01-06', 200)]);
    const matches = pairedCloses(base, peer);
    expect(matches.map(row => row.date)).toEqual(['2026-01-02', '2026-01-03', '2026-01-04', '2026-01-05']);
    expect(returnCorrelation(matches)).toBeCloseTo(1);
    expect(returnCorrelation(matches.slice(1))).toBeNull();
  });
});
