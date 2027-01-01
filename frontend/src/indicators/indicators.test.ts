import { describe, expect, it } from 'vitest';
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import { calculateMlma, createMlmaCalculator, sourceValue } from './mlma';
import { calculateSmc, createSmcCalculator, supportsGapTimeframe } from './smc';

function bar(time: number, open: number, high: number, low: number, close: number, status: ReconciledCandle['status'] = 'final'): ReconciledCandle {
  return { time, timestamp: new Date(time * 1000).toISOString(), open, high, low, close, volume: null, status };
}

describe('MLMA Pine series', () => {
  it('uses the strict output guard, derived sources and MAE warm-up', () => {
    const bars = Array.from({ length: 8 }, (_, i) => bar(i * 60, i + 1, i + 4, i, i + 2));
    expect(sourceValue(bars[0], 'HLCC4')).toBe(2);
    expect(sourceValue(bars[0], 'OHLC4')).toBe(1.75);
    const points = calculateMlma(bars, { window: 3, factor: 2, source: 'Close' }, [0, 0, .8]);
    expect(points.map(point => point.time)).toEqual([240, 300, 360, 420]);
    expect(points[0].value).toBeCloseTo(5.8);
    expect(points[1].upper).toBeNull();
    expect(points[2].upper).toBeCloseTo(8.2);
  });

  it('suppresses missing source windows and resumes when sufficient observations return', () => {
    const bars = Array.from({ length: 10 }, (_, i) => bar(i * 60, i + 1, i + 4, i, i + 2));
    bars[5].close = NaN;
    const points = calculateMlma(bars, { window: 2, factor: 2, source: 'Close' }, [0, 1]);
    expect(points[2].value).toBeNaN();
    expect(points[3].value).toBeNaN();
    expect(points[4].value).toBe(bars[7].close);
  });

  it('replaces a forming bar without mutating the confirmed state', () => {
    const historical = Array.from({ length: 60 }, (_, i) => bar(i * 60, i + 1, i + 3, i, i + 2));
    const settings = { window: 8, factor: 0.2, source: 'Close' };
    const weights = Array.from({ length: 8 }, (_, i) => i === 7 ? .8 : .01);
    const calculate = createMlmaCalculator(settings, weights);
    const previous = calculate(historical);
    for (const current of [bar(3600, 61, 70, 60, 67, 'forming'), bar(3600, 61, 64, 60, 61, 'forming')]) {
      const bars = [...historical, current];
      const baseline = calculateMlma(bars, settings, weights);
      const points = calculate(bars);
      expect(points.slice(0, -1)).toEqual(previous);
      expect(points.at(-1)?.value).toBeCloseTo(baseline.at(-1)!.value, 10);
      expect(points.at(-1)?.upper).toBeCloseTo(baseline.at(-1)!.upper!, 10);
      expect(points.at(-1)?.bullish).toBe(baseline.at(-1)?.bullish);
    }
  });
});

describe('SMC candle confirmation', () => {
  const settings = { mode: 'Historical', style: 'Colored', gaps: true, auto: false, timeframe: 'Chart timeframe',
    extend: 1, bullGap: '#00ff684d', bearGap: '#ff00084d', swingLength: 50, equalBars: 3 };
  const before = [bar(0, 10, 11, 9, 10), bar(60, 11, 14, 10, 13)];
  it('detects and mitigates a split gap and distinguishes provisional events', () => {
    const current = bar(120, 15, 16, 14, 15, 'forming');
    let result = calculateSmc([...before, current], settings, '1m', 'crypto');
    expect(result.events).toEqual([{ type: 'Bullish FVG', time: 120, confirmed: false }]);
    expect(result.drawings.map(box => [box.y, box.endY])).toEqual([[14, 12.5], [12.5, 11]]);
    result = calculateSmc([...before, { ...current, status: 'final' }, bar(180, 14, 15, 10, 12)], settings, '1m', 'crypto');
    expect(result.events[0].confirmed).toBe(true);
    expect(result.drawings).toHaveLength(0);
  });

  it('waits for a higher-timeframe boundary to confirm a gap', () => {
    const bars = [before[0], bar(60, 10, 11, 9, 10), bar(120, 11, 14, 10, 13), bar(180, 13, 14, 12, 13),
      bar(240, 15, 16, 14, 15), bar(300, 15, 17, 14, 16), bar(360, 16, 17, 14, 16, 'forming')];
    const higher = { ...settings, timeframe: '2h' };
    const hourly = bars.map((item, i) => ({ ...item, time: i * 3600 }));
    expect(calculateSmc(hourly.slice(0, -1), higher, '1h', 'crypto').events).toEqual([
      { type: 'Bullish FVG', time: 18000, confirmed: false },
    ]);
    expect(calculateSmc(hourly, higher, '1h', 'crypto').events).toEqual([
      { type: 'Bullish FVG', time: 21600, confirmed: true },
    ]);
    expect(supportsGapTimeframe('5m', '1h')).toBe(false);
  });
  it('rolls back forming state and rebuilds after a historical correction', () => {
    const compute = createSmcCalculator(settings, '1m', 'crypto');
    const forming = bar(120, 15, 16, 14, 15, 'forming');
    const noGap = bar(120, 12, 16, 10, 15, 'forming');
    expect(compute([...before, forming]).events).toHaveLength(1);
    expect(compute([...before, noGap]).events).toHaveLength(0);
    const committed = [...before, { ...forming, status: 'final' as const }];
    const result = compute(committed);
    expect(result).toEqual(calculateSmc(committed, settings, '1m', 'crypto'));
    expect(result.events[0].confirmed).toBe(true);
    const correction = [bar(0, 10, 14, 9, 10), ...committed.slice(1)];
    expect(compute(correction).events).toHaveLength(0);
  });
  it('emits separate structural, equal-level and order-block mitigation events', () => {
    const bars = Array.from({ length: 10000 }, (_, i) => {
      const close = 100 + Math.sin(i / 41) * 10 + Math.sin(i / 3);
      return bar(i * 60, close - .3, close + 1, close - 1, close);
    });
    const result = calculateSmc(bars, {
      ...settings, gaps: false, internal: true, swing: true, internalBull: 'All', internalBear: 'All',
      swingBull: 'All', swingBear: 'All', internalOB: true, internalCount: 5,
      obFilter: 'ATR', mitigation: 'High/Low', equal: true, threshold: .1, extremes: true,
    }, '1m', 'crypto');
    const events = new Set(result.events.map(event => event.type));
    expect([...events]).toEqual(expect.arrayContaining([
      'Internal Bullish BOS', 'Internal Bearish CHoCH', 'EQH', 'EQL', 'internal Bullish OB Breakout',
    ]));
    expect(result.events.every(event => event.confirmed)).toBe(true);
    expect(result.drawings.filter(drawing => drawing.type === 'box').length).toBeLessThanOrEqual(5);
  });
});
