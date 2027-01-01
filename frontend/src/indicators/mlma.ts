// © LuxAlgo. Pine v5 adaptation under CC BY-NC-SA 4.0.
// https://creativecommons.org/licenses/by-nc-sa/4.0/
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import type { Settings } from './preferences';

export interface MlmaPoint {
  time: number;
  value: number;
  upper: number | null;
  lower: number | null;
  bullish: boolean;
  changed: boolean;
}

export function sourceValue(bar: ReconciledCandle, source: string): number {
  const { open, high, low, close } = bar;
  switch (source) {
    case 'Open': return open;
    case 'High': return high;
    case 'Low': return low;
    case 'HL2': return (high + low) / 2;
    case 'HLC3': return (high + low + close) / 3;
    case 'OHLC4': return (open + high + low + close) / 4;
    case 'HLCC4': return (high + low + close + close) / 4;
    default: return close;
  }
}

export function calculateMlma(bars: readonly ReconciledCandle[], settings: Settings, weights: readonly number[]): MlmaPoint[] {
  const window = Number(settings.window);
  if (!Number.isInteger(window) || window < 1 || weights.length !== window) return [];
  const source = bars.map(bar => sourceValue(bar, String(settings.source)));
  const points: MlmaPoint[] = [];
  let meanSum = 0;
  let missing = 0;
  let validErrors = 0;
  let errorSum = 0;
  const errors = new Float64Array(window);
  let bullish = false;
  for (let i = 0; i < bars.length; i++) {
    if (Number.isFinite(source[i])) meanSum += source[i];
    else missing++;
    if (i >= window) {
      if (Number.isFinite(source[i - window])) meanSum -= source[i - window];
      else missing--;
    }
    if (i <= window) continue; // The Pine guard is strictly bar_index > window.
    if (missing) {
      points.push({ time: bars[i].time, value: NaN, upper: null, lower: null, bullish, changed: false });
      continue;
    }
    const mean = meanSum / window;
    let value = 0;
    for (let j = 0; j < window; j++) value += weights[j] * (source[i - window + 1 + j] - mean);
    value += mean;
    const index = validErrors++ % window;
    const error = Math.abs(source[i] - value);
    errorSum += error - errors[index];
    errors[index] = error;
    const mae = validErrors >= window ? Math.max(0, errorSum) / window * Number(settings.factor) : null;
    const upper = mae === null ? null : value + mae;
    const lower = mae === null ? null : value - mae;
    const previous = points.at(-1)?.value;
    const before = bullish;
    if (previous !== undefined && upper !== null && lower !== null) {
      if (bars[i].close > upper && value > previous) bullish = true;
      else if (bars[i].close < lower && value < previous) bullish = false;
    }
    points.push({ time: bars[i].time, value, upper, lower, bullish, changed: before !== bullish });
  }
  return points;
}

// Final candles are reused across repeated replacements of the forming candle.
export function createMlmaCalculator(settings: Settings, weights: readonly number[]) {
  let previous: readonly ReconciledCandle[] = [];
  let confirmed: MlmaPoint[] = [];
  const window = Number(settings.window);
  const source = (bar: ReconciledCandle) => sourceValue(bar, String(settings.source));
  return (bars: readonly ReconciledCandle[]) => {
    const forming = bars.at(-1)?.status === 'forming';
    const count = bars.length - (forming ? 1 : 0);
    if (previous.length !== count || previous.some((bar, index) =>
      bar.time !== bars[index].time || !Object.is(source(bar), source(bars[index])) || bar.close !== bars[index].close)) {
      previous = bars.slice(0, count);
      confirmed = calculateMlma(previous, settings, weights);
    }
    if (!forming || count <= window) return confirmed;
    const recent = bars.slice(-window).map(source);
    if (recent.some(value => !Number.isFinite(value)) ||
      confirmed.slice(1 - window).some(point => !Number.isFinite(point.value))) {
      return calculateMlma(bars, settings, weights);
    }
    const mean = recent.reduce((sum, value) => sum + value, 0) / window;
    const value = recent.reduce((total, value, index) => total + weights[index] * (value - mean), 0) + mean;
    const priorPoints = window === 1 ? [] : confirmed.slice(1 - window);
    const bar = bars[count];
    let mae: number | null = null;
    if (priorPoints.length + 1 === window) {
      let error = Math.abs(value - source(bar));
      priorPoints.forEach((point, index) => {
        error += Math.abs(point.value - source(previous[count - priorPoints.length + index]));
      });
      mae = error / window * Number(settings.factor);
    }
    const upper = mae === null ? null : value + mae;
    const lower = mae === null ? null : value - mae;
    const prior = confirmed.at(-1);
    const bullish = prior && upper !== null && lower !== null
      ? bar.close > upper && value > prior.value ? true
        : bar.close < lower && value < prior.value ? false : prior.bullish
      : false;
    return [...confirmed, { time: bar.time, value, upper, lower, bullish, changed: bullish !== (prior?.bullish ?? false) }];
  };
}
