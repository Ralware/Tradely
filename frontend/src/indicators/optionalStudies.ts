import type { ReconciledCandle } from '../components/charts/candleReconcile';
import { parseTimestampToEpochSeconds } from '../components/charts/liveCandleUtils';
import type { Market } from '../types/api';
import { isIntradayInterval } from '../utils/timeframes';
import type { StudyId } from './indicatorCatalog';
import { trueRange } from './ohlc';
import { periodKey } from './periods';
import type { Settings } from './preferences';

type Comparison = readonly (number | null)[];
type Output = readonly (number | null)[];
interface Context { timeframe: string; market: Market; exchange: string }
export interface StudyPoint { time: number; values: Output }
export interface StudyResult { points: readonly StudyPoint[]; changedFrom: number }
interface Step { values: Output; state: readonly number[] }
type Evaluate = (bars: readonly ReconciledCandle[], at: number, prior: readonly number[], peer: Comparison) => Step;

const single = (value: number | null, state: readonly number[] = []): Step => ({ values: [value], state });
const ema = (value: number, previous: number | undefined, n: number) =>
  previous === undefined ? value : previous + (value - previous) * (2 / (n + 1));
const wilder = (value: number, previous: number, count: number, n: number) =>
  previous + (value - previous) / Math.min(count, n);

/** Series align by opening timestamp and use only finalized observations available at the base close. */
export function alignComparisonCandles(base: readonly ReconciledCandle[], peer: readonly ReconciledCandle[]): (number | null)[] {
  return createComparisonAlignment(peer)(base);
}

function confirmedClose(bar: ReconciledCandle): number | null {
  if (bar.status !== 'final' || !bar.expected_close_at) return null;
  const seconds = parseTimestampToEpochSeconds(bar.expected_close_at);
  if (seconds === null) return null;
  const decimal = /[T ][^ ]*\.(\d+)/.exec(bar.expected_close_at)?.[1] ?? '';
  const millis = seconds * 1000 + Number(decimal.padEnd(3, '0').slice(0, 3));
  return millis > bar.time * 1000 ? millis : null;
}

export function createComparisonAlignment(peer: readonly ReconciledCandle[]) {
  const byOpen = new Map<number, { close: number; price: number }>();
  for (const bar of peer) {
    const close = confirmedClose(bar);
    if (close !== null) byOpen.set(bar.time, { close, price: bar.close });
  }
  const cached: { bar: ReconciledCandle; value: number | null }[] = [];
  return (base: readonly ReconciledCandle[]): (number | null)[] => {
    cached.length = base.length;
    return base.map((bar, index) => {
      if (cached[index]?.bar === bar) return cached[index].value;
      const paired = byOpen.get(bar.time);
      const close = paired ? confirmedClose(bar) : null;
      const value = paired && close !== null && paired.close <= close ? paired.price : null;
      cached[index] = { bar, value };
      return value;
    });
  };
}

function evaluator(id: StudyId, settings: Settings, context: Context): Evaluate {
  const n = Number(settings.length);
  switch (id) {
    case 'sma': return (bars, at, [previous = 0]) => {
      const sum = previous + bars[at].close - (bars[at - n]?.close ?? 0);
      return single(at + 1 < n ? null : sum / n, [sum]);
    };
    case 'ema': return (bars, at, [previous]) => {
      const value = ema(bars[at].close, previous, n);
      return single(at + 1 < n ? null : value, [value]);
    };
    case 'bollinger': return (bars, at, [mean = 0, m2 = 0]) => {
      let count = Math.min(at, n);
      const removed = bars[at - n]?.close;
      if (removed !== undefined) {
        const nextMean = mean + (mean - removed) / --count;
        m2 -= (removed - mean) * (removed - nextMean);
        mean = nextMean;
      }
      const price = bars[at].close;
      const nextMean = mean + (price - mean) / ++count;
      m2 = Math.max(0, m2 + (price - mean) * (price - nextMean));
      const deviation = Math.sqrt(m2 / n) * Number(settings.multiplier);
      return { values: count < n ? [null, null, null] : [nextMean, nextMean + deviation, nextMean - deviation], state: [nextMean, m2] };
    };
    case 'rsi': return (bars, at, [gain = 0, loss = 0]) => {
      if (at === 0) return single(null);
      const delta = bars[at].close - bars[at - 1].close;
      gain = wilder(Math.max(0, delta), gain, at, n);
      loss = wilder(Math.max(0, -delta), loss, at, n);
      return single(at < n ? null : loss === 0 ? gain === 0 ? 50 : 100 : 100 - 100 / (1 + gain / loss), [gain, loss]);
    };
    case 'macd': {
      const fast = Number(settings.fast);
      const slow = Number(settings.slow);
      const signal = Number(settings.signal);
      return (bars, at, [priorFast, priorSlow, priorSignal]) => {
        const nextFast = ema(bars[at].close, priorFast, fast);
        const nextSlow = ema(bars[at].close, priorSlow, slow);
        if (at + 1 < slow) return { values: [null, null, null], state: [nextFast, nextSlow] };
        const value = nextFast - nextSlow;
        const nextSignal = ema(value, priorSignal, signal);
        const ready = at + 2 >= slow + signal;
        return { values: [value, ready ? nextSignal : null, ready ? value - nextSignal : null], state: [nextFast, nextSlow, nextSignal] };
      };
    }
    case 'atr': return (bars, at, [previous = 0]) => {
      const next = wilder(trueRange(bars[at], bars[at - 1]?.close), previous, at + 1, n);
      return single(at + 1 < n ? null : next, [next]);
    };
    case 'volume': return (bars, at) => single(bars[at].volume);
    case 'vwap': {
      const { timeframe, market, exchange } = context;
      if (!isIntradayInterval(timeframe)) return () => single(null);
      return (bars, at, [previousSession, value = 0, volume = 0, missing = 0]) => {
        const bar = bars[at];
        const currentSession = periodKey(bar.time, '1d', timeframe, market, exchange);
        if (previousSession !== currentSession) { value = 0; volume = 0; missing = 0; }
        if (bar.volume === null || bar.volume < 0 || !Number.isFinite(bar.volume)) missing = 1;
        else {
          value += (bar.high + bar.low + bar.close) / 3 * bar.volume;
          volume += bar.volume;
        }
        return single(missing || volume === 0 ? null : value / volume, [currentSession, value, volume, missing]);
      };
    }
    case 'momentum': return (bars, at) => single(at < n ? null : bars[at].close - bars[at - n].close);
    case 'roc': return (bars, at) => single(percentChange(bars[at].close, bars[at - n]?.close));
    case 'percentage': return (bars, at) => single(percentChange(bars[at].close, bars[0].close));
    case 'ratio': return (bars, at, _prior, peer) => single(peer[at] ? bars[at].close / peer[at]! : null);
    case 'spread': return (bars, at, _prior, peer) => single(peer[at] == null ? null : bars[at].close - peer[at]!);
    case 'correlation': return (bars, at, prior, peer) => correlate(bars, at, prior, peer, n);
  }
}

function percentChange(value: number, base: number | null | undefined): number | null {
  return base ? (value / base - 1) * 100 : null;
}

function correlate(bars: readonly ReconciledCandle[], at: number, prior: readonly number[], peer: Comparison, n: number): Step {
  if (!at || peer[at] == null || peer[at - 1] == null || peer[at - 1] === 0 || bars[at - 1].close === 0) return single(null);
  let [count = 0, xMean = 0, yMean = 0, m2x = 0, m2y = 0, cross = 0] = prior;
  if (count === n) {
    const x = bars[at - n].close / bars[at - n - 1].close - 1;
    const y = peer[at - n]! / peer[at - n - 1]! - 1;
    count--;
    const nextX = xMean + (xMean - x) / count;
    const nextY = yMean + (yMean - y) / count;
    m2x -= (x - xMean) * (x - nextX);
    m2y -= (y - yMean) * (y - nextY);
    cross -= (x - xMean) * (y - nextY);
    xMean = nextX;
    yMean = nextY;
  }
  const x = bars[at].close / bars[at - 1].close - 1;
  const y = peer[at]! / peer[at - 1]! - 1;
  count++;
  const nextX = xMean + (x - xMean) / count;
  const nextY = yMean + (y - yMean) / count;
  m2x = Math.max(0, m2x + (x - xMean) * (x - nextX));
  m2y = Math.max(0, m2y + (y - yMean) * (y - nextY));
  cross += (x - xMean) * (y - nextY);
  const varianceFloor = 16 * Number.EPSILON ** 2 * count;
  const value = count < n || m2x <= varianceFloor || m2y <= varianceFloor ? null
    : Math.max(-1, Math.min(1, cross / Math.sqrt(m2x * m2y)));
  return single(value, [count, nextX, nextY, m2x, m2y, cross]);
}

interface Row extends StudyPoint { state: readonly number[]; bar: ReconciledCandle; peer: number | null }
export function createOptionalStudy(id: StudyId, settings: Settings, context: Context) {
  const calculate = evaluator(id, settings, context);
  const rows: Row[] = [];
  return (bars: readonly ReconciledCandle[], peer: Comparison = []): StudyResult => {
    let at = 0;
    const reuse = Math.min(rows.length, bars.length);
    for (; at < reuse; at++) {
      const row = rows[at];
      const bar = bars[at];
      if (row.peer !== (peer[at] ?? null) || (row.bar !== bar && (row.bar.time !== bar.time || row.bar.high !== bar.high
        || row.bar.low !== bar.low || row.bar.close !== bar.close || row.bar.volume !== bar.volume))) break;
    }
    const changedFrom = at;
    rows.length = at;
    for (; at < bars.length; at++) {
      const step = calculate(bars, at, rows[at - 1]?.state ?? [], peer);
      rows.push({ time: bars[at].time, values: step.values, state: step.state, bar: bars[at], peer: peer[at] ?? null });
    }
    return { points: rows, changedFrom };
  };
}
