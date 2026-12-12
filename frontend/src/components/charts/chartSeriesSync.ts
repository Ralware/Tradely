import type {
  CandlestickData,
  HistogramData,
  UTCTimestamp,
} from 'lightweight-charts';
import type { ReconciledCandle } from './candleReconcile';

export interface CandlePointColors {
  up: string;
  down: string;
  neutral: string;
  forming?: string;
  volumeUp: string;
  volumeDown: string;
  volumeNeutral: string;
}

export interface CandleSeriesLike {
  setData(data: CandlestickData<UTCTimestamp>[]): void;
  update(bar: CandlestickData<UTCTimestamp>): void;
}

export interface VolumeSeriesLike {
  setData(data: HistogramData<UTCTimestamp>[]): void;
  update(bar: HistogramData<UTCTimestamp>): void;
}

export interface ChartSyncState {
  key: string;
  candles: ReconciledCandle[];
  trendColors?: ReadonlyMap<number, string>;
  mutation?: 'update' | 'replace';
}

export function candleColor(candle: ReconciledCandle, colors: Pick<CandlePointColors, 'up' | 'down' | 'neutral'>): string {
  return candle.close > candle.open ? colors.up : candle.close < candle.open ? colors.down : colors.neutral;
}

export function candlePoint(
  candle: ReconciledCandle,
  colors: CandlePointColors,
  override?: string,
): CandlestickData<UTCTimestamp> {
  const color = override ?? candleColor(candle, colors);
  return {
    time: candle.time as UTCTimestamp,
    open: candle.open,
    high: candle.high,
    low: candle.low,
    close: candle.close,
    color,
    borderColor: candle.status === 'forming' ? colors.forming ?? color : color,
    wickColor: candle.status === 'forming' ? colors.forming ?? color : color,
  };
}

export function volumePoint(
  candle: ReconciledCandle,
  colors: CandlePointColors,
): HistogramData<UTCTimestamp> | null {
  // Unknown volume is omitted rather than drawn as a fabricated zero.
  if (candle.volume === null) return null;
  return {
    time: candle.time as UTCTimestamp,
    value: candle.volume,
    color: candle.close > candle.open
      ? colors.volumeUp
      : candle.close < candle.open
        ? colors.volumeDown
        : colors.volumeNeutral,
  };
}

function sameCandle(left: ReconciledCandle, right: ReconciledCandle): boolean {
  return left === right || (left.time === right.time
    && left.open === right.open
    && left.high === right.high
    && left.low === right.low
    && left.close === right.close
    && left.volume === right.volume
    && left.status === right.status);
}

function canUpdateNewest(
  previous: ChartSyncState | null,
  key: string,
  candles: ReconciledCandle[],
  requiresVolume: boolean,
  trendColors?: ReadonlyMap<number, string>,
): boolean {
  if (!previous || previous.key !== key || previous.candles.length === 0) return false;
  const sameLength = candles.length === previous.candles.length;
  if (!sameLength && candles.length !== previous.candles.length + 1) {
    return false;
  }
  const prefixLength = previous.candles.length - Number(sameLength);
  for (let index = 0; index < prefixLength; index += 1) {
    const candle = candles[index];
    if (!sameCandle(previous.candles[index], candle)
      || previous.trendColors?.get(candle.time) !== trendColors?.get(candle.time)) return false;
  }
  // `update()` requires a monotonically newer bar; a time regression must be
  // written with `setData` instead.
  if (candles[candles.length - 1].time < previous.candles[previous.candles.length - 1].time) {
    return false;
  }
  // A null volume cannot be removed with update(); force a full setData.
  return !requiresVolume || candles[candles.length - 1]?.volume !== null;
}

/**
 * Push reconciled candles into the chart series. History or key changes use
 * `setData`; a changed newest bar uses `update` so the viewport is stable.
 */
export function syncChartSeries(params: {
  key: string;
  candles: ReconciledCandle[];
  previous: ChartSyncState | null;
  candleSeries: CandleSeriesLike;
  volumeSeries?: VolumeSeriesLike;
  colors: CandlePointColors;
  trendColors?: ReadonlyMap<number, string>;
}): ChartSyncState {
  const { key, candles, previous, candleSeries, volumeSeries, colors, trendColors } = params;
  const sameColors = Boolean(previous?.key === key && (previous.trendColors === trendColors
    || previous.candles.every(bar => previous.trendColors?.get(bar.time) === trendColors?.get(bar.time))));
  // Identical payloads (the common poll case) must not touch the chart.
  if (
    previous
    && sameColors
    && previous.key === key
    && previous.candles.length === candles.length
    && previous.candles.every((candle, index) => sameCandle(candle, candles[index]))
  ) {
    return previous;
  }
  const incremental = canUpdateNewest(previous, key, candles, Boolean(volumeSeries), trendColors);
  if (incremental) {
    const newest = candles[candles.length - 1];
    candleSeries.update(candlePoint(newest, colors, trendColors?.get(newest.time)));
    const volume = volumePoint(newest, colors);
    if (volume) volumeSeries?.update(volume);
  } else {
    candleSeries.setData(candles.map(candle => candlePoint(candle, colors, trendColors?.get(candle.time))));
    volumeSeries?.setData(candles.flatMap(candle => {
      const point = volumePoint(candle, colors);
      return point ? [point] : [];
    }));
  }

  return { key, candles, trendColors, mutation: incremental ? 'update' : 'replace' };
}

export interface LogicalRange {
  from: number;
  to: number;
}

/**
 * Restoring a stored viewport must not hide the newest completed/forming bars.
 * Shift (never stretch) the stored range so the last `minBars` are visible.
 */
export function ensureRangeIncludesLatest(
  range: LogicalRange,
  lastIndex: number,
  minBars = 2,
): LogicalRange {
  if (lastIndex < 0) return range;
  const minimumFrom = lastIndex - Math.max(0, minBars - 1);
  const maximumTo = lastIndex + 1;
  const span = Math.max(1, range.to - range.from);

  if (range.to < maximumTo) {
    const shift = maximumTo - range.to;
    return { from: range.from + shift, to: range.to + shift };
  }
  if (range.from > minimumFrom) {
    const shift = minimumFrom - range.from;
    return { from: range.from + shift, to: range.to + shift };
  }
  if (span < minBars) {
    return { from: lastIndex - minBars + 1, to: lastIndex + 1 };
  }
  return range;
}
