import { expect, it } from 'vitest';
import type { Candle } from '../types/api';
import { backfillReplayCloseTimes } from './replayHistoryMetadata';

it('upgrades only replay close metadata for exact archived observations', () => {
  const original: Candle = {
    timestamp: '2025-11-28T14:30:00Z', open: 10, high: 13, low: 9, close: 12, volume: 14,
  };
  const verified: Candle = { ...original, timestamp: '2025-11-28T14:30:00+00:00', expected_close_at: '2025-11-28T18:00:00Z' };
  const cache = [original, { ...original, volume: 20 }, { ...original, expected_close_at: '2025-11-28T18:05:00Z' }];
  expect(backfillReplayCloseTimes(cache, [verified])).toEqual([
    { ...original, expected_close_at: verified.expected_close_at }, cache[1], cache[2],
  ]);
  expect(cache[0]).not.toHaveProperty('expected_close_at');
  expect(backfillReplayCloseTimes(cache, [{ ...verified, expected_close_at: original.timestamp }])).toBe(cache);
});
