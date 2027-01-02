import { describe, it, expect } from 'vitest';
import { createSnapshotEngine, settings, visibleSettings } from './snapshot';
import { prepareStudies } from '../indicators/prepareStudies';
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import type { Instrument } from '../types/api';

const instrument = { instrument_id: 'crypto:TEST:X', market: 'crypto', exchange: 'TEST' } as Instrument;
const bar = (i: number, open: number, low: number, high: number, close: number): ReconciledCandle => {
  const time = 1704067200 + i * 86400;
  return {
    time,
    timestamp: new Date(time * 1000).toISOString(),
    expected_close_at: new Date((time + 86400) * 1000).toISOString(),
    open,
    low,
    high,
    close,
    status: 'final',
    volume: 1,
  };
};
describe('Shared chart replay', () => {
  it('retains native event prices, lifecycle and indicator output across incremental updates', () => {
    let seed = 42;
    const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const bars = Array.from({ length: 1500 }, (_, i) => {
      const v = 100 + Math.sin(i / 9) * 6 + Math.sin(i / 69) * 13 + random() * 2;
      return bar(i, v, v - 0.6, v + 0.6, v + random() - 0.5);
    });
    const config = settings();
    // Different BB and KC windows also exercise partially overlapping envelopes.
    config.superview_squeeze_v1.bbLength = 15;
    Object.assign(config.superview_smc_v1, { swingLength: 10, auto: false, threshold: 0.5 });
    const { superview_smc_v1: c, superview_squeeze_v1: m } = visibleSettings(config);
    const chart = prepareStudies([], 'test', '1d', 'crypto', 'TEST', c, m);
    const calculate = createSnapshotEngine(instrument, '1d', config);
    const seen = new Set<string>();
    for (const count of [300, 900, 1500, 1100]) {
      const prefix = bars.slice(0, count),
        actual = calculate(prefix),
        view = chart.calcSmc!(prefix);
      expect(actual.momentum).toEqual(chart.calcSqueeze!(prefix));
      for (const scope of ['Internal', 'Swing'] as const) {
        const latest = view.events.filter((e) => e.type.startsWith(scope + ' ') && /(BOS|CHoCH)$/.test(e.type)).at(-1);
        if (latest)
          expect(actual.native[scope === 'Internal' ? 'internal' : 'swing']).toBe(
            latest.type.includes('Bullish') ? 1 : -1
          );
      }
      for (const e of view.events) {
        seen.add(e.type);
        expect(
          actual.events
            .get(e.type)
            ?.some(
              (x) => x.formationTime === e.time && x.originTime === e.originTime && x.availableAt === e.availableAt
            ),
          e.type
        ).toBe(true);
      }
      for (const d of view.drawings) {
        if (d.type === 'box' && !d.label) {
          const kind = d.extend ? 'OB' : 'FVG';
          const mid = (d.y + d.endY!) / 2;
          expect(
            actual.zones.some(
              (z) =>
                z.type.endsWith(kind) &&
                z.invalid == null &&
                z.low <= mid &&
                z.high >= mid &&
                z.availableAt === d.availableAt
            ),
            kind
          ).toBe(true);
        }
        if (!d.label) continue;
        if (['HH', 'HL', 'LH', 'LL'].includes(d.label)) {
          seen.add(d.label);
          expect(
            actual.events.get(d.label)?.some((x) => x.origin === d.from && x.low === d.y && x.index === d.from + 10)
          ).toBe(true);
        }
        if (/^(Strong|Weak|P[DMW][HL]|Premium|Discount|Equilibrium)/.test(d.label)) {
          expect(actual.levels.get(d.label)?.high).toBeCloseTo(d.y, 10);
          if (d.endY != null) expect(actual.levels.get(d.label)?.low).toBeCloseTo(d.endY, 10);
        }
      }
      expect(actual.zones.some((z) => z.invalid != null)).toBe(true);
    }
    const all = calculate(bars);
    expect(new Set(all.momentum.map((p) => p.momentumState))).toEqual(
      new Set([null, 'positiveRising', 'positiveFalling', 'negativeRising', 'negativeFalling'])
    );
    expect(new Set(all.momentum.map((p) => p.squeeze))).toEqual(
      new Set([null, 'squeezeOn', 'squeezeOff', 'noSqueeze'])
    );
    for (const key of [
      'HH',
      'HL',
      'LH',
      'LL',
      'Bullish FVG',
      'Bearish FVG',
      'EQH',
      'EQL',
      'Swing Bullish BOS',
      'Swing Bearish CHoCH',
      'internal Bullish OB Breakout',
    ])
      expect(seen.has(key), key).toBe(true);
  });
  it('derives divergence at confirmed swings and detects a sweep without a closing breakout', () => {
    const config = settings();
    config.superview_smc_v1.swingLength = 10;
    config.superview_squeeze_v1.kcLength = 5;
    const calculate = createSnapshotEngine(instrument, '1d', config);
    const bars = Array.from({ length: 800 }, (_, i) => {
      const p = 200 + Math.cos(i / 7) * 8 + Math.sin(i / 39) * 6 + Math.cos(i / 3);
      return bar(i, p, p - 1, p + 1, p);
    });
    const result = calculate(bars);
    for (const side of ['Bullish', 'Bearish']) {
      const lows = side === 'Bullish',
        direction = lows ? 1 : -1;
      const events = result.events.get(side + ' divergence') ?? [];
      expect(events.length).toBeGreaterThan(0);
      const pivots = result.events.get(lows ? 'Swing Low' : 'Swing High')!;
      for (const e of events) {
        const n = pivots.findIndex((x) => x.origin === e.origin);
        expect(e.index).toBe(e.origin + 10);
        expect(direction * (pivots[n].low - pivots[n - 1].low)).toBeLessThan(0);
        expect(
          direction * (result.momentum[e.origin].momentum! - result.momentum[pivots[n - 1].origin].momentum!)
        ).toBeGreaterThan(0);
      }
    }
    const test = calculate([bar(0, 100, 98, 102, 100), bar(1, 100, 99, 103, 101)]);
    expect(test.events.get('PDH sweep')?.length).toBe(1);
    expect(test.events.get('PDH rejection')?.length).toBe(1);
    expect(test.events.has('PDH breakout')).toBe(false);
    expect(test.levels.get('PDH')?.lastContact).toBe(1);
  });
  it('separates partial penetration, repeated contact, a full touch and strict invalidation', () => {
    const config = settings();
    config.superview_smc_v1.auto = false;
    const run = createSnapshotEngine(instrument, '1d', config);
    const bars = [
      bar(0, 98, 96, 100, 99),
      bar(1, 99, 98, 124, 122),
      bar(2, 123, 120, 130, 125),
      bar(3, 120, 113, 124, 120),
      bar(4, 121, 119, 125, 122),
      bar(5, 124, 121, 128, 125),
      bar(6, 121, 100, 125, 122),
      bar(7, 120, 99, 122, 112),
    ];
    expect(run(bars.slice(0, 6)).zones[0]).toMatchObject({ penetration: 35, tests: 1, index: 2 });
    expect(run(bars.slice(0, 7)).zones[0].invalid).toBeUndefined();
    expect(run(bars).zones[0]).toMatchObject({ invalid: 7, tests: 2, penetration: 100 });
    expect(run(bars.slice(0, 6)).zones[0].invalid).toBeUndefined();
  });
});
