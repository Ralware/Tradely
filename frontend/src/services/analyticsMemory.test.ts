import { describe, expect, it, vi } from 'vitest';
import { AnalyticsMemoryBudget } from './analyticsMemory';

describe('shared analytics memory budget', () => {
  it('evicts the least recently used data across stores while retaining an active snapshot', () => {
    const budget = new AnalyticsMemoryBudget(100, 3);
    const snapshotEvicted = vi.fn();
    const analysisEvicted = vi.fn();
    const candlesEvicted = vi.fn();
    budget.reserve('snapshot:active', { bytes: 40, evict: snapshotEvicted, pinned: () => true });
    budget.reserve('analysis:old', { bytes: 30, evict: analysisEvicted });
    budget.reserve('candles:old', { bytes: 25, evict: candlesEvicted });
    budget.touch('analysis:old');
    expect(budget.reserve('snapshot:new', { bytes: 25, evict: vi.fn() })).toBe(true);
    expect(candlesEvicted).toHaveBeenCalledTimes(1);
    expect(snapshotEvicted).not.toHaveBeenCalled();
    expect(analysisEvicted).not.toHaveBeenCalled();
    expect(budget.reserve('snapshot:oversized', { bytes: 80, evict: vi.fn() })).toBe(false);
    expect(analysisEvicted).not.toHaveBeenCalled();
  });
});
