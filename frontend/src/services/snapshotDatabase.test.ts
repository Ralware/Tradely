import { describe, expect, it } from 'vitest';
import { evictions } from './snapshotDatabase';

describe('snapshot storage budgets', () => {
  const rows = [2, 3, 9, 5].map((bytes, accessed) => ({
    instrumentId: String(accessed), interval: '1d', bytes, accessed,
  }));
  it('keeps recently used bundles that fit within both limits', () => {
    expect(evictions(rows, 2, 8).map((row) => row.instrumentId)).toEqual(['2', '0']);
  });
  it('retains older data when a single new snapshot exceeds the byte budget', () => {
    expect(evictions(rows, 4, 4).map((row) => row.instrumentId)).toEqual(['3', '2', '0']);
  });
});
