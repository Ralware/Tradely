import { describe, expect, it } from 'vitest';
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import { createSmcCalculator } from './smc';
import { periodKey, supportsGapTimeframe } from './periods';
import { createSuperTrendCalculator, type SuperTrendInputs } from './supertrend';
import { createSqueezeCalculator, regressionEndpoint, type SqueezeInputs } from './squeezeMomentum';
import { prepareStudies } from './prepareStudies';
import { researchIndicators } from './researchRegistry';
import { freezeTimeline } from '../services/replayEngine';
import type { DatasetIdentity } from '../services/datasetIdentity';

export const basis: DatasetIdentity = {
  provider_id: 'test', provider_symbol: 'TEST', adjustment_mode: 'raw', aggregation_version: 'session-v1',
  session_policy: 'continuous', dataset_revision: 1, action_basis_revision: 0, price_basis_status: 'verified',
};
const origin = Date.UTC(2025, 0, 1) / 1000;
export function candle(index: number, price: number, width = 60): ReconciledCandle {
  const time = origin + index * width;
  return {
    time, timestamp: new Date(time * 1000).toISOString(), expected_close_at: new Date((time + width) * 1000).toISOString(),
    open: price, high: price + 1, low: price - 1, close: price, volume: null, status: 'final',
  };
}

const trend: SuperTrendInputs = { atrPeriod: 2, source: 'HL2', multiplier: 1, wilder: true,
  timeframe: 'Chart timeframe', waitForClose: true };
const squeeze: SqueezeInputs = { bbLength: 2, bbMultiplier: 2, kcLength: 2, kcMultiplier: 1.5,
  trueRange: false, compatibility: 'Corrected' };

describe('research indicator numerical fixtures', () => {
  it('seeds Wilder and SMA separately and crosses previous recursive bands', () => {
    const bars = [10, 11, 12, 7, 14].map((price, i) => candle(i, price));
    const wilder = createSuperTrendCalculator(trend, '1m', 'crypto')(bars);
    expect(wilder.map(point => point.tr)).toEqual([2, 2, 2, 6, 8]);
    expect(wilder.map(point => point.atr)).toEqual([null, 2, 2, 4, 6]);
    expect(wilder.map(point => point.up)).toEqual([null, 9, 10, 10, 8]);
    expect(wilder.map(point => point.down)).toEqual([null, 13, 13, 11, 11]);
    expect(wilder.map(point => point.trend)).toEqual([1, 1, 1, -1, 1]);
    expect(wilder.filter(point => point.changed).map(point => point.time)).toEqual([bars[3].time, bars[4].time]);
    const simple = createSuperTrendCalculator({ ...trend, wilder: false }, '1m', 'crypto')(bars);
    expect(simple.map(point => point.atr)).toEqual([null, null, 2, 4, 7]);
  });

  it('returns the OLS endpoint and separates Bollinger compatibility from momentum', () => {
    expect(regressionEndpoint([1, 4, 5])).toBeCloseTo(16 / 3);
    const bars = [10, 14, 18, 21].map((price, i) => candle(i, price));
    const corrected = createSqueezeCalculator(squeeze)(bars);
    const original = createSqueezeCalculator({ ...squeeze, compatibility: 'Original script' })(bars);
    expect(corrected[1]).toMatchObject({ bb: [8, 16], kc: [9, 15], squeeze: 'squeezeOff', momentum: null });
    expect(original[1]).toMatchObject({ bb: [9, 15], kc: [9, 15], squeeze: 'noSqueeze' });
    expect(corrected.map(point => point.momentum)).toEqual([null, null, 2, 1.5]);
    expect(original.map(point => point.momentum)).toEqual(corrected.map(point => point.momentum));
    expect(corrected.map(point => point.momentumState)).toEqual([null, null, 'positiveRising', 'positiveFalling']);
    const flat = createSqueezeCalculator({ ...squeeze, kcLength: 1 })([candle(0, 10)]);
    expect(flat[0].momentumState).toBe('negativeRising');
  });

  it('publishes higher-frame SuperTrend at the close and distinguishes previews', () => {
    const bars = Array.from({ length: 10 }, (_, i) => candle(i, 10 + i));
    const config = { ...trend, timeframe: '5m', atrPeriod: 1 };
    const confirmed = createSuperTrendCalculator(config, '1m', 'crypto');
    const preview = createSuperTrendCalculator({ ...config, waitForClose: false }, '1m', 'crypto');
    expect(confirmed(bars.slice(0, 4))).toEqual([]);
    expect(preview(bars.slice(0, 4)).at(-1)).toMatchObject({ provisional: true, changed: false });
    expect(confirmed(bars.slice(0, 5)).at(-1)).toMatchObject({ provisional: false, time: bars[4].time, tr: 6 });
    expect(confirmed(bars).map(point => point.time)).toEqual([bars[4].time, bars[9].time]);
    expect(createSuperTrendCalculator({ ...config, timeframe: '1m' }, '5m', 'crypto')(bars)).toEqual([]);
  });

  it('does not confirm incomplete higher-frame buckets across missing crypto candles', () => {
    const bars = Array.from({ length: 10 }, (_, i) => candle(i, 10 + i)).filter((_, i) => i !== 2);
    const config = { ...trend, timeframe: '5m', atrPeriod: 1 };
    const confirmation = createSuperTrendCalculator(config, '1m', 'crypto')(bars);
    expect(confirmation.map(point => point.time)).toEqual([bars.at(-1)!.time]);
    expect(confirmation[0].atr).toBe(6);
  });

  it('confirms the shortened equity bucket and handles exchange-local daylight saving', () => {
    const opened = Date.UTC(2025, 10, 28, 14, 30) / 1000;
    const bars = [100, 101, 102, 104].map((price, index) => {
      const time = opened + index * 3600;
      const end = time + (index === 3 ? 1800 : 3600);
      return { ...candle(index, price), time, timestamp: new Date(time * 1000).toISOString(),
        expected_close_at: new Date(end * 1000).toISOString() };
    });
    const calc = createSuperTrendCalculator({ ...trend, timeframe: '4h', atrPeriod: 1 }, '1h', 'global', 'NASDAQ');
    expect(calc(bars.slice(0, 3))).toEqual([]);
    expect(calc(bars).at(-1)).toMatchObject({ time: bars[3].time, provisional: false });
    const summer = Date.UTC(2025, 6, 1, 13, 30) / 1000;
    expect(periodKey(opened, '4h', '1h', 'global', 'NASDAQ') % 86400).toBe(9.5 * 3600);
    expect(periodKey(summer, '4h', '1h', 'global', 'NASDAQ') % 86400).toBe(9.5 * 3600);
    expect(supportsGapTimeframe('4h', '1h', 'global', 'HKEX')).toBe(false);
  });

  it('keeps higher-frame FVG out of the active renderer until the closing observation', () => {
    const prices = [10, 10, 10, 10, 10, 12, 13, 14, 16, 16, 20, 20, 20, 20, 20, 10];
    const bars = prices.map((price, i) => candle(i, price));
    const config = { ...researchIndicators.superview_smc_v1.defaults, timeframe: '5m', auto: false };
    const calculate = createSmcCalculator(config, '1m', 'crypto', { confirmedGapsOnly: true });
    expect(calculate(bars.slice(0, 14)).events.filter(event => event.type.includes('FVG'))).toEqual([]);
    expect(calculate(bars.slice(0, 15)).events.find(event => event.type === 'Bullish FVG')).toMatchObject({
      time: bars[14].time, availableAt: bars[14].time + 60, confirmed: true,
    });
    expect(calculate(bars).drawings.filter(item => item.type === 'box')).toEqual([]);
  });

  it('uses the previous day, week and month levels even as the next interval forms', () => {
    const bars = [100, 110, 116, 150].map((price, i) => candle(i, price, 86400));
    const config = { ...researchIndicators.superview_smc_v1.defaults, daily: true, weekly: true, monthly: true };
    expect(createSmcCalculator(config, '1d', 'crypto', { confirmedGapsOnly: true, previousSameTimeframeLevels: true })(bars).drawings
      .filter(drawing => drawing.label?.startsWith('PD')).map(drawing => [drawing.label, drawing.y]))
      .toEqual([['PDH', 117], ['PDL', 115]]);
  });

  it('preserves earlier ties and isolates provisional extremes when tracking completed periods', () => {
    const bars = Array.from({ length: 48 }, (_, i) => candle(i, [100, 120, 120, 80, 80][i % 5], 3600));
    const config = { ...researchIndicators.superview_smc_v1.defaults, daily: true };
    const calculate = createSmcCalculator(config, '1h', 'crypto', { confirmedGapsOnly: true });
    const levels = (rows: ReconciledCandle[]) => calculate(rows).drawings
      .filter(drawing => drawing.label?.startsWith('PD')).map(drawing => [drawing.label, drawing.from, drawing.y]);
    expect(levels(bars.slice(0, 24))).toEqual([]);
    expect(levels([...bars.slice(0, 24), { ...candle(24, 300, 3600), status: 'forming' }])).toEqual([['PDH', 1, 121], ['PDL', 3, 79]]);
    expect(levels(bars)).toEqual([['PDH', 1, 121], ['PDL', 3, 79]]);
    expect(levels([...bars, candle(48, 500, 3600)])).toEqual([['PDH', 26, 121], ['PDL', 24, 79]]);
  });
});

describe('replay prefix and mutable future isolation', () => {
  const config = { ...researchIndicators.superview_smc_v1.defaults, timeframe: '5m', daily: true, weekly: true, monthly: true };
  const factories = [
    () => createSmcCalculator(config, '1m', 'crypto', { confirmedGapsOnly: true }),
    () => createSuperTrendCalculator({ ...trend, timeframe: '5m', waitForClose: false }, '1m', 'crypto'),
    () => createSqueezeCalculator(squeeze),
  ] as const;
  const historic = Array.from({ length: 600 }, (_, i) => {
    const bar = candle(i, 100 + Math.sin(i / 11) * 10 + Math.cos(i / 3));
    return { ...bar, open: bar.close - .2 };
  });

  it('matches independent prefix computations through forward, backward and suffix mutations', () => {
    let rng = 0x17a31;
    const random = () => (rng = (Math.imul(rng, 1664525) + 1013904223) >>> 0);
    for (const make of factories) {
      const calculate = make();
      const frozen = freezeTimeline(historic, basis);
      for (const cursor of [0, 3, 100, 199, 200, 359, 360, 548, 130, ...Array.from({ length: 20 }, () => random() % 599)]) {
        const reference = make()(historic.slice(0, cursor + 1));
        const changed = historic.map((bar, i) => i <= cursor ? bar : candle(i, 500 + random() % 10_000));
        expect(calculate(frozen.prefix(cursor))).toEqual(reference);
        expect(make()(freezeTimeline(changed, basis).prefix(cursor))).toEqual(reference);
      }
    }
  });

  it('profiles forward append and deterministic rewind with 10,000 existing bars', () => {
    const bars = Array.from({ length: 10_000 }, (_, i) => candle(i, 100 + Math.sin(i / 41) * 12 + Math.cos(i / 13)));
    const frozen = freezeTimeline(bars, basis);
    const calculators = factories.map(make => make());
    const startAt = performance.now();
    for (const compute of calculators) compute(frozen.prefix(9799));
    const readyAt = performance.now();
    for (let cursor = 9800; cursor < 10_000; cursor++) for (const compute of calculators) compute(frozen.prefix(cursor));
    const endAt = performance.now();
    for (const compute of calculators) compute(frozen.prefix(4500));
    console.info('Indicator profile (ms): initialization %s; 200 steps %s; rewind %s',
      (readyAt - startAt).toFixed(2), (endAt - readyAt).toFixed(2), (performance.now() - endAt).toFixed(2));
    expect(frozen.count).toBe(10_000);
  });
});

describe('SuperView study reuse', () => {
  const smc = { ...researchIndicators.superview_smc_v1.defaults, stEnabled: true };
  const squeezeSettings = researchIndicators.superview_squeeze_v1.defaults;
  const prepare = (history?: ReconciledCandle[], key = 'BTC.1m', settings = smc) =>
    prepareStudies(history, key, '1m', 'crypto', 'BINANCE', settings, squeezeSettings);

  it('resumes only the released live dataset with the same view and settings', () => {
    const history = [candle(0, 100)];
    const first = prepare(history);
    first.release();
    const resumed = prepare(history);
    expect(resumed.calcSmc).toBe(first.calcSmc);
    expect(resumed.calcTrend).toBe(first.calcTrend);
    expect(resumed.calcSqueeze).toBe(first.calcSqueeze);
    for (const other of [prepare(), prepare(history.slice()), prepare(history, 'ETH.1m'),
      prepare(history, 'BTC.1m', { ...smc, stEnabled: false })]) {
      expect(other.calcSmc).not.toBe(first.calcSmc);
    }
    prepare(history.slice()).release();
    expect(prepare(history).calcSmc).not.toBe(first.calcSmc);
  });

  it('matches a cold calculation after a forming update, finalization and historical correction', () => {
    const history = Array.from({ length: 320 }, (_, i) => candle(i, 100 + Math.sin(i / 7) * 5));
    const first = prepare(history);
    const run = (studies: ReturnType<typeof prepare>, rows: ReconciledCandle[]) =>
      [studies.calcSmc!(rows), studies.calcTrend!(rows), studies.calcSqueeze!(rows)];
    run(first, [...history, { ...candle(320, 107), status: 'forming' }]);
    first.release();
    const resumed = prepare(history);
    const final = [...history, candle(320, 105)];
    const corrected = final.map((bar, i) => i === 245 ? candle(i, 140) : bar);
    for (const rows of [history, final, corrected]) {
      expect(run(resumed, rows)).toEqual(run(prepare(), rows));
    }
  });
});
