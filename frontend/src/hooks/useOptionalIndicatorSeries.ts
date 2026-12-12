import { useLayoutEffect, useRef, type RefObject } from 'react';
import {
  HistogramSeries, LineSeries, LineStyle,
  type IChartApi, type IPaneApi, type ISeriesApi, type PriceFormatCustom, type Time, type UTCTimestamp,
} from 'lightweight-charts';
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import { indicatorCatalog, studyIds, type CatalogEntries, type StudyId } from '../indicators/indicatorCatalog';
import { createOptionalStudy, type StudyPoint } from '../indicators/optionalStudies';
import type { Settings } from '../indicators/preferences';
import tokens from '../styles/tokens.json';
import type { Market } from '../types/api';

export interface OptionalIndicatorChartOptions {
  entries: CatalogEntries;
  comparison?: readonly (number | null)[];
  comparisonStatus?: string;
}

type StudySeries = ISeriesApi<'Line'> | ISeriesApi<'Histogram'>;
const decimalFormat = new Intl.NumberFormat(undefined, { maximumSignificantDigits: 6 });
const scientificFormat = new Intl.NumberFormat(undefined, { notation: 'scientific', maximumSignificantDigits: 5 });
export const studyValueFormat: PriceFormatCustom = {
  type: 'custom', minMove: 1e-12,
  formatter: value => {
    const magnitude = Math.abs(value);
    return (magnitude && (magnitude < .00001 || magnitude >= 10000000) ? scientificFormat : decimalFormat).format(value);
  },
};
interface Study {
  pane?: IPaneApi<Time>;
  series: StudySeries[];
  settings?: Settings;
  calculate?: ReturnType<typeof createOptionalStudy>;
  contextKey?: string;
  length: number;
}
function addStudy(chart: IChartApi, id: StudyId, color: string): Study {
  const { name, group } = indicatorCatalog[id];
  const pane = group === 'Price overlays' ? undefined : chart.addPane();
  pane?.setStretchFactor(.23);
  const host = pane ?? chart;
  const options = { color, priceLineVisible: false, crosshairMarkerVisible: false, lastValueVisible: Boolean(pane) };
  const series: StudySeries[] = [];
  if (id === 'volume') {
    series.push(host.addSeries(HistogramSeries, { ...options, title: name, priceFormat: { type: 'volume' } }));
  } else {
    const priceFormat = id === 'roc' || id === 'percentage' ? { type: 'percent', precision: 2, minMove: .01 } as const
      : id === 'correlation' ? { type: 'price', precision: 3, minMove: .001 } as const
      : pane && id !== 'rsi' ? studyValueFormat : undefined;
    const line = host.addSeries(LineSeries, { ...options, title: name, lineWidth: 1, ...(priceFormat && { priceFormat }) });
    series.push(line);
    if (id === 'bollinger') {
      for (const side of ['Upper', 'Lower']) series.push(host.addSeries(LineSeries, { ...options,
        title: side, lineWidth: 1, lineStyle: LineStyle.Dashed }));
    }
    if (id === 'macd') {
      series.push(host.addSeries(LineSeries, { ...options, color: tokens.colors.amber, title: 'Signal', lineWidth: 1,
        priceFormat: studyValueFormat }));
      series.push(host.addSeries(HistogramSeries, { ...options, color: tokens.colors.violet, title: 'Histogram',
        lastValueVisible: false, priceFormat: studyValueFormat }));
    }
    if (id === 'rsi') {
      for (const price of [30, 70]) line.createPriceLine({ price, color: tokens.colors.faint, lineStyle: LineStyle.Dotted,
        lineWidth: 1, axisLabelVisible: false });
    }
  }
  return { pane, series, length: 0 };
}

function plot(point: StudyPoint, index: number) {
  const time = point.time as UTCTimestamp;
  const value = point.values[index];
  return value == null || !Number.isFinite(value) ? { time } : { time, value };
}

export function useOptionalIndicatorSeries(chart: RefObject<IChartApi | null>, candles: readonly ReconciledCandle[],
  viewKey: string, timeframe: string, market: Market, exchange: string, options?: OptionalIndicatorChartOptions) {
  const current = useRef<{ api: IChartApi; studies: Map<StudyId, Study> }>(null);
  const entries = options?.entries;
  const peer = options?.comparison;
  useLayoutEffect(() => {
    const api = chart.current;
    if (!api) return;
    if (current.current?.api !== api) current.current = { api, studies: new Map() };
    const { studies } = current.current;
    const axis = api.timeScale();
    const range = axis.getVisibleLogicalRange();
    let topologyChanged = false;
    for (const id of studyIds) {
      const entry = entries?.[id];
      let study = studies.get(id);
      if (!entry?.enabled || !entry.visible) {
        if (study) {
          if (study.pane) api.removePane(study.pane.paneIndex());
          else study.series.forEach(series => api.removeSeries(series));
          studies.delete(id);
          topologyChanged = true;
        }
        continue;
      }
      const color = String(entry.values.color);
      if (!study) {
        study = addStudy(api, id, color);
        studies.set(id, study);
        topologyChanged = true;
      }
      if (!study.calculate || study.settings !== entry.values || study.contextKey !== viewKey) {
        study.calculate = createOptionalStudy(id, entry.values, { timeframe, market, exchange });
        study.contextKey = viewKey;
        study.settings = entry.values;
        study.series.forEach((series, index) => { if (id !== 'macd' || index === 0) series.applyOptions({ color }); });
      }
      const { points, changedFrom } = study.calculate(candles, indicatorCatalog[id].group === 'Comparison' ? peer : undefined);
      const appendOrReplaceTail = points.length >= study.length && changedFrom >= study.length - 1 && study.length > 0;
      study.series.forEach((series, index) => {
        if (!appendOrReplaceTail) series.setData(points.map(point => plot(point, index)));
        else if (changedFrom < points.length) {
          for (let i = changedFrom; i < points.length; i++) series.update(plot(points[i], index));
        }
      });
      study.length = points.length;
    }
    if (topologyChanged && range && candles.length) axis.setVisibleLogicalRange(range);
  }, [chart, candles, entries, exchange, market, peer, timeframe, viewKey]);
}
