import { describe, expect, it } from 'vitest';
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import { catalogIds, defaultEntry, parseCatalog, studyIds, validateStudySettings, type StudyId } from './indicatorCatalog';
import { alignComparisonCandles, createOptionalStudy } from './optionalStudies';
import type { Settings } from './preferences';
import { researchDefaults } from './researchSettings';

const origin = Date.UTC(2026, 0, 1) / 1000;
const iso = (time: number) => new Date(time * 1000).toISOString();
const bar = (close: number, index: number, volume: number | null = 1): ReconciledCandle => {
  const time = origin + index * 3600;
  return { time, close, open: close, low: close - 1, high: close + 1, timestamp: iso(time),
    expected_close_at: iso(time + 3600), volume, status: 'final' };
};
const context = { timeframe: '1h', market: 'crypto', exchange: 'BINANCE' } as const;
const fixed = [10, 12, 15, 14, 18].map((close, index) => bar(close, index));
function series(id: StudyId, overrides: Settings = {}, bars = fixed, peer?: readonly (number | null)[]) {
  return createOptionalStudy(id, { ...defaultEntry(id).values, ...overrides }, context)(bars, peer).points.map(point => point.values);
}

describe('optional indicator calculations', () => {
  it('matches SMA and Tradely first-observation EMA warm-up', () => {
    expect(series('sma', { length: 3 })).toEqual([[null], [null], [37 / 3], [41 / 3], [47 / 3]]);
    expect(series('ema', { length: 3 })).toEqual([[null], [null], [13], [13.5], [15.75]]);
  });

  it('calculates rolling population Bollinger bands', () => {
    const actual = series('bollinger', { length: 3, multiplier: 2 });
    expect(actual.slice(0, 2)).toEqual([[null, null, null], [null, null, null]]);
    actual.slice(2).forEach(([middle, upper, lower], index) => {
      const window = fixed.slice(index, index + 3);
      const mean = window.reduce((sum, row) => sum + row.close, 0) / 3;
      const deviation = Math.sqrt(window.reduce((sum, row) => sum + (row.close - mean) ** 2, 0) / 3);
      expect(middle).toBeCloseTo(mean, 12);
      expect(upper).toBeCloseTo(mean + 2 * deviation, 12);
      expect(lower).toBeCloseTo(mean - 2 * deviation, 12);
    });
  });

  it('uses SMA-seeded Wilder smoothing in RSI and gap-aware ATR', () => {
    const rsi = series('rsi', { length: 3 });
    expect(rsi.slice(0, 3)).toEqual([[null], [null], [null]]);
    expect(rsi[3][0]).toBeCloseTo(100 * 5 / 6, 12);
    expect(rsi[4][0]).toBeCloseTo(100 * 11 / 12, 12);
    expect(series('rsi', { length: 2 }, [10, 10, 10].map((price, index) => bar(price, index)))[2]).toEqual([50]);
    const atr = series('atr', { length: 3 });
    expect(atr[2][0]).toBeCloseTo(3, 12);
    expect(atr[3][0]).toBeCloseTo(8 / 3, 12);
    expect(atr[4][0]).toBeCloseTo(31 / 9, 12);
  });

  it('calculates MACD, signal and signed histogram with their individual warm-ups', () => {
    const actual = series('macd', { fast: 2, slow: 3, signal: 2 });
    expect(actual[1]).toEqual([null, null, null]);
    expect(actual[2][0]).toBeCloseTo(7 / 9, 12);
    expect(actual[2].slice(1)).toEqual([null, null]);
    expect(actual[3][0]).toBeCloseTo(23 / 54, 12);
    expect(actual[3][1]).toBeCloseTo(44 / 81, 12);
    expect(actual[3][2]).toBeCloseTo(-19 / 162, 12);
  });

  it('handles real zero volume, gaps, daily VWAP reset, and unsupported intervals', () => {
    const bars = [bar(10, 0, 1), bar(14, 1, 3), bar(20, 2, 0), bar(17, 3, null), bar(18, 4, 3), bar(20, 24, 2)];
    expect(series('volume', {}, bars)).toEqual([[1], [3], [0], [null], [3], [2]]);
    expect(series('vwap', {}, bars)).toEqual([[10], [13], [13], [null], [null], [20]]);
    expect(createOptionalStudy('vwap', defaultEntry('vwap').values, { ...context, timeframe: '1d' })(bars).points
      .every(point => point.values[0] === null)).toBe(true);
  });

  it('measures momentum, percent rate of change and anchored percentage performance', () => {
    expect(series('momentum', { length: 2 })).toEqual([[null], [null], [5], [2], [3]]);
    expect(series('roc', { length: 2 })[2][0]).toBeCloseTo(50, 12);
    expect(series('percentage')[4][0]).toBeCloseTo(80, 12);
  });

  it('uses only finalized observations closed by the primary bar, without forwarding gaps', () => {
    const aligned = alignComparisonCandles(fixed, [bar(20, 0), { ...bar(24, 1), expected_close_at: iso(fixed[1].time + 3600.5) },
      { ...bar(30, 2), status: 'forming' }, { ...bar(28, 3), expected_close_at: undefined }, bar(36, 4), bar(40, 5)]);
    expect(aligned).toEqual([20, null, null, null, 36]);
    expect(series('ratio', {}, fixed, aligned)).toEqual([[.5], [null], [null], [null], [.5]]);
    expect(series('spread', {}, fixed, aligned)).toEqual([[-10], [null], [null], [null], [-18]]);
    expect(alignComparisonCandles([{ ...fixed[0], status: 'forming' }], [bar(20, 0)])).toEqual([null]);
  });

  it('calculates rolling Pearson correlation of returns and rewarms after missing pairs', () => {
    const bars = fixed.concat(bar(16, 5), bar(21, 6), bar(20, 7));
    const peer = bars.map(row => row.close * 2);
    const positive = series('correlation', { length: 3 }, bars, peer);
    positive.slice(3).forEach(([value]) => expect(value).toBeCloseTo(1, 12));
    const inverse = bars.map((_row, index) => {
      if (!index) return 100;
      return 100 * bars.slice(1, index + 1).reduce((price, current, offset) => price * (2 - current.close / bars[offset].close), 1);
    });
    series('correlation', { length: 3 }, bars, inverse).slice(3).forEach(([value]) => expect(value).toBeCloseTo(-1, 12));
    const gap = peer.map((value, index) => index === 3 ? null : value);
    expect(series('correlation', { length: 3 }, bars, gap).slice(0, 7)).toEqual(Array.from({ length: 7 }, () => [null]));
    expect(series('correlation', { length: 3 }, bars, gap)[7][0]).toBeCloseTo(1, 12);
    expect(series('correlation', { length: 3 }, bars, bars.map((_bar, index) => 100 * 1.1 ** index))
      .every(([value]) => value === null)).toBe(true);
  });

  it('restores all study results under rewind and recalculates from a revised candle', () => {
    const bars = Array.from({ length: 70 }, (_, i) => bar(10 + 3 * Math.sin(i / 4) + i / 3, i, 1 + i % 10));
    const peer = alignComparisonCandles(bars, bars.map(row => ({ ...row, close: row.close * 2 + Math.cos(row.time) })));
    for (const id of studyIds) {
      const values = defaultEntry(id).values;
      const calc = createOptionalStudy(id, values, context);
      for (const count of [45, 46, 68, 44, 70]) {
        const prefix = bars.slice(0, count);
        const peerPrefix = peer.slice(0, count);
        expect(calc(prefix, peerPrefix).points).toEqual(createOptionalStudy(id, values, context)(prefix, peerPrefix).points);
      }
      const revised = bars.map((row, i) => i === 38 ? bar(row.close + 5, i) : row);
      const next = calc(revised, peer);
      expect(next.changedFrom).toBe(38);
      expect(next.points).toEqual(createOptionalStudy(id, values, context)(revised, peer).points);
    }
  });
});

describe('indicator catalog persistence', () => {
  it('defaults to the research setup and recovers from invalid browser preferences', () => {
    const state = parseCatalog('invalid');
    expect(catalogIds.filter(key => state.entries[key].enabled)).toEqual(['superview_smc_v1', 'superview_squeeze_v1']);
    expect(validateStudySettings('sma', { length: 12, color: '#123456ff' })).toEqual({ length: 12, color: '#123456ff' });
    expect(() => validateStudySettings('sma', { length: '12', color: '#123456ff' })).toThrow('Length');
    expect(() => validateStudySettings('macd', { fast: 26, slow: 12, signal: 9, color: '#123456ff' })).toThrow('fast length');
  });

  it('validates restored layouts, comparison identity and both research preset packages', () => {
    const state = parseCatalog(null);
    state.entries.sma = { enabled: true, visible: false, values: { length: 12, color: '#123456ff' } };
    state.entries.volumeProfile.enabled = true;
    state.comparison = { id: 'crypto:BINANCE:BTCUSDT', symbol: 'BTCUSDT', currency: 'USDT' };
    const preset = { name: 'Review', entries: state.entries, comparison: state.comparison, research: {
      superview_smc_v1: researchDefaults('superview_smc_v1'), superview_squeeze_v1: researchDefaults('superview_squeeze_v1'),
    } };
    const restored = parseCatalog(JSON.stringify({ ...state, presets: [preset, { ...preset, research: {} }] }));
    expect(restored.entries.sma).toEqual(state.entries.sma);
    expect(restored.entries.volumeProfile.enabled).toBe(true);
    expect(restored.comparison).toEqual(state.comparison);
    expect(restored.presets).toEqual([preset]);
  });
});
