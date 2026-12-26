import type {
  CandlestickData,
  HistogramData,
  UTCTimestamp,
} from 'lightweight-charts';
import type { ReconciledCandle } from './candleReconcile';

export interface CandlePointColors {
  up: string;
  down: string;
  downBorder?: string;
  neutral: string;
  forming?: string;
  volumeUp: string;
  volumeDown: string;
  volumeNeutral: string;
}

export interface CandleSeriesLike {
  setData(data: CandlestickData<UTCTimestamp>[]): void;
  update(bar: CandlestickData<UTCTimestamp>): void;
  pop?(count: number): void;
}

export interface VolumeSeriesLike {
  setData(data: HistogramData<UTCTimestamp>[]): void;
  update(bar: HistogramData<UTCTimestamp>): void;
  pop?(count: number): void;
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
  const stroke = !override && candle.close < candle.open && colors.downBorder ? colors.downBorder : color;
  return {
    time: candle.time as UTCTimestamp,
    open: candle.open,
    high: candle.high,
    low: candle.low,
    close: candle.close,
    color,
    borderColor: candle.status === 'forming' ? colors.forming ?? stroke : stroke,
    wickColor: candle.status === 'forming' ? colors.forming ?? stroke : stroke,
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

function seriesMutation(
  previous: ChartSyncState | null,
  key: string,
  candles: ReconciledCandle[],
  requiresVolume: boolean,
  canTruncate: boolean,
  trendColors?: ReadonlyMap<number, string>,
): 'update' | 'replace' | 'truncate' | 'unchanged' {
  if (!previous || previous.key !== key) return 'replace';
  const old = previous.candles;
  const sameColors = previous.trendColors === trendColors;
  if (old === candles && sameColors) return 'unchanged';
  const sameLength = candles.length === old.length;
  if (sameLength && !old.length) return 'unchanged';
  const truncate = candles.length < old.length;
  if (!old.length || candles.length > old.length + 1 || (truncate && !canTruncate)) return 'replace';
  const prefixLength = truncate ? candles.length : old.length - Number(sameLength);
  for (let index = 0; index < prefixLength; index += 1) {
    const candle = candles[index];
    if (!sameCandle(old[index], candle)
      || (!sameColors && previous.trendColors?.get(candle.time) !== trendColors?.get(candle.time))) return 'replace';
  }
  if (truncate) return 'truncate';
  const newest = candles[candles.length - 1];
  const previousNewest = old[old.length - 1];
  if (sameLength && sameCandle(previousNewest, newest)
    && (sameColors || previous.trendColors?.get(newest.time) === trendColors?.get(newest.time))) return 'unchanged';
  if (sameLength ? newest.time !== previousNewest.time : newest.time <= previousNewest.time) return 'replace';
  // An already plotted volume point can only be removed with setData.
  const removesVolume = requiresVolume && newest.time === previousNewest.time && newest.volume === null && previousNewest.volume !== null;
  return removesVolume ? 'replace' : 'update';
}

/**
 * Push reconciled candles into the chart series. History or key changes use
 * `setData`; an unchanged prefix uses `update` or `pop` at the newest edge.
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
  const canTruncate = Boolean(candleSeries.pop && (!volumeSeries || volumeSeries.pop));
  const mutation = seriesMutation(previous, key, candles, Boolean(volumeSeries), canTruncate, trendColors);
  if (mutation === 'unchanged' && previous) return previous;
  if (mutation === 'update') {
    const newest = candles[candles.length - 1];
    candleSeries.update(candlePoint(newest, colors, trendColors?.get(newest.time)));
    const volume = volumePoint(newest, colors);
    if (volume) volumeSeries?.update(volume);
  } else if (mutation === 'truncate' && previous) {
    candleSeries.pop?.(previous.candles.length - candles.length);
    if (volumeSeries) {
      let removed = 0;
      for (let index = candles.length; index < previous.candles.length; index++) {
        if (previous.candles[index].volume !== null) removed++;
      }
      if (removed) volumeSeries.pop?.(removed);
    }
  } else {
    candleSeries.setData(candles.map(candle => candlePoint(candle, colors, trendColors?.get(candle.time))));
    volumeSeries?.setData(candles.flatMap(candle => {
      const point = volumePoint(candle, colors);
      return point ? [point] : [];
    }));
  }

  return { key, candles, trendColors, mutation: mutation === 'replace' ? 'replace' : 'update' };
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
