// Squeeze Momentum formulas by LazyBear. See docs/SUPERVIEW_INDICATORS.md.
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import { sameOhlc, trueRange } from './ohlc';

export type MomentumState = 'positiveRising' | 'positiveFalling' | 'negativeFalling' | 'negativeRising';
export type SqueezeState = 'squeezeOn' | 'squeezeOff' | 'noSqueeze';
export interface SqueezeInputs {
  bbLength: number;
  bbMultiplier: number;
  kcLength: number;
  kcMultiplier: number;
  trueRange: boolean;
  compatibility: string;
}
export interface SqueezePoint {
  time: number;
  momentum: number | null;
  momentumState: MomentumState | null;
  squeeze: SqueezeState | null;
  bb: [number, number] | null;
  kc: [number, number] | null;
}

export function regressionEndpoint(values: readonly number[]): number {
  const n = values.length;
  const middle = (n - 1) / 2;
  let sum = 0;
  let covariance = 0;
  for (let i = 0; i < n; i++) {
    sum += values[i];
    covariance += (i - middle) * values[i];
  }
  return sum / n + (n === 1 ? 0 : covariance * middle / (n * (n * n - 1) / 12));
}

export function createSqueezeCalculator(inputs: SqueezeInputs) {
  const { bbLength, bbMultiplier, kcLength, kcMultiplier, compatibility } = inputs;
  const multiplier = compatibility === 'Original script' ? kcMultiplier : bbMultiplier;
  let previous: readonly ReconciledCandle[] = [];
  const residuals: number[] = [];
  const points: SqueezePoint[] = [];
  return (bars: readonly ReconciledCandle[]): readonly SqueezePoint[] => {
    let common = 0;
    while (common < bars.length && common < previous.length && sameOhlc(previous[common], bars[common])) common++;
    points.length = common;
    residuals.length = common;
    for (let i = common; i < bars.length; i++) {
      const bar = bars[i];
      let bb: SqueezePoint['bb'] = null;
      let kc: SqueezePoint['kc'] = null;
      let squeeze: SqueezeState | null = null;
      if (i >= bbLength - 1) {
        const window = bars.slice(i + 1 - bbLength, i + 1);
        const mean = window.reduce((sum, row) => sum + row.close, 0) / bbLength;
        const deviation = Math.sqrt(window.reduce((sum, row) => sum + (row.close - mean) ** 2, 0) / bbLength);
        bb = [mean - multiplier * deviation, mean + multiplier * deviation];
      }
      if (i >= kcLength - 1) {
        let high = -Infinity;
        let low = Infinity;
        let sum = 0;
        let range = 0;
        for (let j = i + 1 - kcLength; j <= i; j++) {
          const row = bars[j];
          high = Math.max(high, row.high);
          low = Math.min(low, row.low);
          sum += row.close;
          range += inputs.trueRange ? trueRange(row, bars[j - 1]?.close) : row.high - row.low;
        }
        const mean = sum / kcLength;
        const deviation = range / kcLength * kcMultiplier;
        if (!inputs.trueRange || i >= kcLength) kc = [mean - deviation, mean + deviation];
        residuals[i] = bar.close - ((high + low) / 2 + mean) / 2;
      } else {
        residuals[i] = NaN;
      }
      if (bb && kc) {
        squeeze = bb[0] > kc[0] && bb[1] < kc[1] ? 'squeezeOn'
          : bb[0] < kc[0] && bb[1] > kc[1] ? 'squeezeOff' : 'noSqueeze';
      }
      const momentum = i >= 2 * (kcLength - 1) ? regressionEndpoint(residuals.slice(i + 1 - kcLength)) : null;
      const before = points[i - 1]?.momentum ?? 0;
      const momentumState = momentum === null ? null : momentum > 0
        ? (momentum > before ? 'positiveRising' : 'positiveFalling')
        : (momentum < before ? 'negativeFalling' : 'negativeRising');
      points.push({ time: bar.time, momentum, momentumState, squeeze, bb, kc });
    }
    previous = bars;
    return points.slice();
  };
}

