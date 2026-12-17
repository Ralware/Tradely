import type { UTCTimestamp } from 'lightweight-charts';
import type { IndicatorSeriesRow } from '../../types/api';
import { parseTimestampToEpochSeconds } from './liveCandleUtils';

export function numeric(value: number | string | null | undefined): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

export function indexIndicators(series: IndicatorSeriesRow[] | null) {
  const byTime = new Map<number, IndicatorSeriesRow>();
  const times = (series ?? []).map((row) => {
    const time = parseTimestampToEpochSeconds(row.timestamp) as UTCTimestamp | null;
    if (time !== null) byTime.set(time, row);
    return time;
  });

  // Hover uses the last row at a time. Plots retain source order and duplicate timestamps.
  function points(field: string) {
    const result: Array<{ time: UTCTimestamp; value: number }> = [];
    series?.forEach((row, index) => {
      const time = times[index];
      const value = numeric(row[field]);
      if (time !== null && value !== null) result.push({ time, value });
    });
    return result;
  }

  return { byTime, points };
}
