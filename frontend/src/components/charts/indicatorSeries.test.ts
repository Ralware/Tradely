import { expect, it } from 'vitest';
import { indexIndicators } from './indicatorSeries';

it('keeps plot order and last-row hover semantics while excluding invalid samples', () => {
  const base = { timestamp: '2026-01-01T00:00:00Z', open: 1, high: 1, low: 1, close: 1, volume: 1 };
  const last = { ...base, rsi: 0, macd: Number.NaN };
  const indexed = indexIndicators([
    { ...base, timestamp: 'invalid', rsi: 42 },
    { ...base, rsi: 50, macd: '3' },
    last,
  ]);
  const time = Date.parse(base.timestamp) / 1000;
  expect(indexed.byTime.get(time)).toBe(last);
  expect(indexed.points('rsi')).toEqual([{ time, value: 50 }, { time, value: 0 }]);
  expect(indexed.points('macd')).toEqual([]);
  expect(indexIndicators(null).points('rsi')).toEqual([]);
});
