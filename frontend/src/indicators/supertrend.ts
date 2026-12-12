// Recursive calculation from the supplied SMC + SuperTrend reference.
// See docs/SUPERVIEW_INDICATORS.md for attribution and source terms.
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import type { Market } from '../types/api';
import { closesIntradayBucket, knownPeriodClose, periodKey, supportsGapTimeframe } from './periods';
import { sameOhlc, trueRange } from './ohlc';

export interface SuperTrendInputs {
  atrPeriod: number;
  source: string;
  multiplier: number;
  wilder: boolean;
  timeframe: string;
  waitForClose: boolean;
}
type Ohlc = Pick<ReconciledCandle, 'open' | 'high' | 'low' | 'close'>;

export interface SuperTrendPoint {
  time: number;
  tr: number;
  atr: number | null;
  up: number | null;
  down: number | null;
  trend: 1 | -1;
  anchor: number;
  changed: boolean;
  provisional: boolean;
}

function sourceValue(bar: Ohlc, source: string): number {
  switch (source) {
    case 'Open': return bar.open;
    case 'High': return bar.high;
    case 'Low': return bar.low;
    case 'Close': return bar.close;
    case 'HLC3': return (bar.high + bar.low + bar.close) / 3;
    case 'OHLC4': return (bar.open + bar.high + bar.low + bar.close) / 4;
    case 'HLCC4': return (bar.high + bar.low + 2 * bar.close) / 4;
    default: return (bar.high + bar.low) / 2;
  }
}

function createBands(inputs: SuperTrendInputs) {
  const ranges: number[] = [];
  let sum = 0;
  let previous: SuperTrendPoint | undefined;
  let previousClose: number | undefined;
  return (bar: Ohlc, time: number, confirmed: boolean): SuperTrendPoint => {
    const range = trueRange(bar, previousClose);
    const countRange = inputs.wilder || previousClose !== undefined;
    const outgoing = ranges.length >= inputs.atrPeriod ? ranges[ranges.length - inputs.atrPeriod] : 0;
    const nextSum = countRange ? sum + range - outgoing : sum;
    const atr = inputs.wilder && previous?.atr != null ? previous.atr + (range - previous.atr) / inputs.atrPeriod
      : ranges.length + Number(countRange) >= inputs.atrPeriod ? nextSum / inputs.atrPeriod : null;
    const source = sourceValue(bar, inputs.source);
    const baseUp = atr === null ? null : source - atr * inputs.multiplier;
    const baseDown = atr === null ? null : source + atr * inputs.multiplier;
    const priorUp = previous?.up ?? baseUp;
    const priorDown = previous?.down ?? baseDown;
    const up = baseUp !== null && priorUp !== null && previousClose !== undefined && previousClose > priorUp
      ? Math.max(baseUp, priorUp) : baseUp;
    const down = baseDown !== null && priorDown !== null && previousClose !== undefined && previousClose < priorDown
      ? Math.min(baseDown, priorDown) : baseDown;
    const priorTrend = previous?.trend ?? 1;
    const trend = priorTrend === -1 && priorDown !== null && bar.close > priorDown ? 1
      : priorTrend === 1 && priorUp !== null && bar.close < priorUp ? -1 : priorTrend;
    const point = { time, tr: range, atr, up, down, trend, anchor: sourceValue(bar, 'OHLC4'),
      changed: Boolean(previous && trend !== priorTrend), provisional: !confirmed };
    if (confirmed) {
      if (countRange) ranges.push(range);
      sum = nextSum;
      previous = point;
      previousClose = bar.close;
    }
    return point;
  };
}

export function createSuperTrendCalculator(inputs: SuperTrendInputs, chartFrame: string, market: Market, exchange?: string) {
  const target = inputs.timeframe === 'Chart timeframe' ? chartFrame : inputs.timeframe;
  const same = target === chartFrame;
  let bands = createBands(inputs);
  let previous: readonly ReconciledCandle[] = [];
  let count = 0;
  let bucket: { key: number; price: Ohlc; complete: boolean; contiguous: boolean; lastClose: number } | undefined;
  const points: SuperTrendPoint[] = [];
  return (bars: readonly ReconciledCandle[]): readonly SuperTrendPoint[] => {
    if (!supportsGapTimeframe(target, chartFrame, market, exchange)) return [];
    if (count > bars.length || previous.some((row, i) => i < count && !sameOhlc(row, bars[i]))) {
      count = 0;
      points.length = 0;
      bucket = undefined;
      bands = createBands(inputs);
    }
    let provisional: SuperTrendPoint | undefined;
    for (let i = count; i < bars.length; i++) {
      const bar = bars[i];
      const final = bar.status === 'final';
      if (same) {
        const value = bands(bar, bar.time, final);
        if (final) points.push(value);
        else provisional = value;
      } else {
        const key = periodKey(bar.time, target, chartFrame, market, exchange);
        if (final && bucket && bucket.key !== key) {
          if (!bucket.complete && market !== 'crypto') points.push(bands(bucket.price, bar.time, true));
          if (market === 'crypto' && (!bucket.complete || knownPeriodClose(bucket.key, target, market) !== key)) {
            bands = createBands(inputs);
          }
        }
        const existing = bucket?.key === key ? bucket : undefined;
        const price: Ohlc = existing ? { open: existing.price.open,
          high: Math.max(existing.price.high, bar.high), low: Math.min(existing.price.low, bar.low), close: bar.close } : bar;
        const close = knownPeriodClose(key, target, market);
        const lastClose = Date.parse(bar.expected_close_at ?? '') / 1000;
        const contiguous = market !== 'crypto' || (existing ? existing.contiguous && existing.lastClose === bar.time : bar.time === key);
        const complete = final && contiguous && (close !== null ? lastClose === close
          : closesIntradayBucket(bar.time, lastClose, target, chartFrame, market, exchange));
        if (complete) {
          const value = bands(price, bar.time, true);
          if (points.at(-1)?.time === bar.time) points[points.length - 1] = value;
          else points.push(value);
        }
        else if (!inputs.waitForClose && contiguous) {
          const value = bands(price, bar.time, false);
          // Only the current preview can change. Confirmed markers are emitted once.
          if (points.at(-1)?.time !== bar.time) provisional = { ...value, changed: false };
        }
        if (final) bucket = { key, price, complete, contiguous, lastClose };
      }
      if (final) count++;
    }
    // A paused prefix ending inside a bucket still has a current preview.
    if (!same && !inputs.waitForClose && !provisional && bucket?.contiguous && !bucket.complete && bars.length
      && points.at(-1)?.time !== bars.at(-1)!.time) {
      provisional = { ...bands(bucket.price, bars.at(-1)!.time, false), changed: false };
    }
    previous = bars;
    return provisional ? [...points, provisional] : points.slice();
  };
}
