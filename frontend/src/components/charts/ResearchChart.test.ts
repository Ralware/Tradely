import { describe, expect, it } from 'vitest';
import type { Candle } from '../../types/api';
import { legendStatus } from './ResearchChart';

describe('chart freshness', () => {
  it.each([
    ['stale', 'Stale'], ['reconnecting', 'Reconnecting'], ['delayed', 'Delayed'],
    ['provider-dependent', 'Indicative data'], ['live', 'Live'],
  ])('labels a retained forming candle as %s', (freshness, label) => {
    expect(legendStatus({ mode: 'live', candles: [], forming: {} as Candle, freshness }).label).toBe(label);
  });
});
