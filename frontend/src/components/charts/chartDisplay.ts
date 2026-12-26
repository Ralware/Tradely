import {
  AreaSeries, BarSeries, BaselineSeries, HistogramSeries, LineSeries,
  type BarData, type CandlestickData, type HistogramData, type IChartApi,
  type ISeriesApi, type PriceFormat, type SingleValueData, type UTCTimestamp,
} from 'lightweight-charts';
import { tokens } from '../../styles/theme';
import { candlePoint, volumePoint, type CandlePointColors, type ChartSyncState, type VolumeSeriesLike } from './chartSeriesSync';

export const CHART_DISPLAY_TYPES = [
  { id: 'candlestick', label: 'Candlestick' },
  { id: 'bar', label: 'OHLC bar' },
  { id: 'line', label: 'Line' },
  { id: 'area', label: 'Area' },
  { id: 'baseline', label: 'Baseline' },
  { id: 'volume', label: 'Volume histogram' },
] as const;
export type ChartDisplayType = typeof CHART_DISPLAY_TYPES[number]['id'];

type CandlePoint = CandlestickData<UTCTimestamp>;
type VolumePoint = HistogramData<UTCTimestamp>;
const hiddenCandle = (point: CandlePoint): CandlePoint => ({
  ...point, color: 'transparent', wickColor: 'transparent', borderColor: 'transparent',
});
const toClose = (point: CandlePoint): SingleValueData<UTCTimestamp> => ({ time: point.time, value: point.close });
const nativeOptions = { priceLineVisible: false, lastValueVisible: false } as const;
const priceOptions = { ...nativeOptions, crosshairMarkerVisible: false, lineWidth: 2 } as const;
const seriesColors = () => {
  const { seriesBlue, seriesUpFill, seriesDownFill } = tokens.chart;
  return { seriesBlue, seriesUpFill, seriesDownFill };
};

interface AlternateSeries {
  setData(points: CandlePoint[]): void;
  update(point: CandlePoint): void;
  pop(count: number): void;
  setFormat(priceFormat: PriceFormat): void;
  remove(): void;
}

function projectSeries<T extends 'Bar' | 'Line' | 'Area' | 'Baseline',
  P extends BarData<UTCTimestamp> | SingleValueData<UTCTimestamp>>(
  chart: IChartApi,
  series: ISeriesApi<T> & { setData(data: P[]): void; update(point: P): void },
  project: (point: CandlePoint) => P,
): AlternateSeries {
  return {
    setData: points => series.setData(points.map(project)),
    update: point => series.update(project(point)),
    pop: count => { series.pop(count); },
    setFormat: priceFormat => series.applyOptions({ priceFormat }),
    remove: () => chart.removeSeries(series),
  };
}

/** The price anchor owns scale, marker and primitives for the life of the chart. */
export class ChartDisplay {
  private type: ChartDisplayType = 'candlestick';
  private alternate?: AlternateSeries;
  private volumeDisplay?: ISeriesApi<'Histogram'>;
  private baseline?: ISeriesApi<'Baseline'>;
  private baselineValue?: number;
  private showVolume = true;

  constructor(
    private readonly chart: IChartApi,
    private readonly anchor: ISeriesApi<'Candlestick'>,
    private readonly colors: CandlePointColors,
    private readonly volumeOverlay?: ISeriesApi<'Histogram'>,
  ) {}

  readonly candles = {
    setData: (points: CandlePoint[]) => {
      this.setAnchorData(points);
      this.setAlternateData(points);
    },
    update: (point: CandlePoint) => {
      this.anchor.update(this.type === 'candlestick' ? point : hiddenCandle(point));
      this.alternate?.update(point);
    },
    pop: (count: number) => {
      this.anchor.pop(count);
      this.alternate?.pop(count);
    },
  };

  private readonly volumes: VolumeSeriesLike = {
    setData: (points: VolumePoint[]) => {
      this.volumeOverlay?.setData(points);
      this.volumeDisplay?.setData(points);
    },
    update: (point: VolumePoint) => {
      this.volumeOverlay?.update(point);
      this.volumeDisplay?.update(point);
    },
    pop: (count: number) => {
      this.volumeOverlay?.pop(count);
      this.volumeDisplay?.pop(count);
    },
  };

  get volumeSeries() { return this.volumeDisplay || this.volumeOverlay ? this.volumes : undefined; }

  setFormat(priceFormat: PriceFormat) {
    this.anchor.applyOptions({ priceFormat });
    this.alternate?.setFormat(priceFormat);
  }

  setVolumeOverlay(visible: boolean) {
    this.showVolume = visible;
    this.volumeOverlay?.applyOptions({ visible: visible && this.type !== 'volume' });
  }

  setType(type: ChartDisplayType, data: ChartSyncState | null) {
    if (this.type === type) return;
    const recolorAnchor = this.type === 'candlestick' || type === 'candlestick';
    const scale = this.chart.timeScale();
    const previousRange = scale.getVisibleLogicalRange();
    this.alternate?.remove();
    if (this.volumeDisplay) this.chart.removeSeries(this.volumeDisplay);
    const volumeDisplay = type === 'volume' ? this.chart.addSeries(HistogramSeries, { ...nativeOptions, priceScaleId: 'left',
      priceFormat: { type: 'volume' }, base: 0 }) : undefined;
    volumeDisplay?.priceScale().applyOptions({ scaleMargins: { top: .12, bottom: .05 } });
    this.volumeDisplay = volumeDisplay;
    this.baseline = undefined;
    this.baselineValue = undefined;
    this.type = type;
    this.alternate = this.createAlternate(type);
    this.alternate?.setFormat(this.anchor.options().priceFormat);
    this.chart.applyOptions({ leftPriceScale: { visible: type === 'volume', borderColor: tokens.chart.border } });
    this.setVolumeOverlay(this.showVolume);
    if (data && (recolorAnchor || this.alternate)) {
      const points = data.candles.map(bar => candlePoint(bar, this.colors, data.trendColors?.get(bar.time)));
      if (recolorAnchor) this.setAnchorData(points);
      this.setAlternateData(points);
    }
    if (data && volumeDisplay) volumeDisplay.setData(data.candles.flatMap(bar => {
      const point = volumePoint(bar, this.colors);
      return point ? [point] : [];
    }));
    if (previousRange) scale.setVisibleLogicalRange(previousRange);
  }

  private setAnchorData(points: CandlePoint[]) {
    this.anchor.setData(this.type === 'candlestick' ? points : points.map(hiddenCandle));
  }

  private setAlternateData(points: CandlePoint[]) {
    if (this.baseline && points.length && this.baselineValue !== points[0].close) {
      this.baselineValue = points[0].close;
      this.baseline.applyOptions({ baseValue: { type: 'price', price: this.baselineValue } });
    }
    this.alternate?.setData(points);
  }

  private createAlternate(type: ChartDisplayType): AlternateSeries | undefined {
    const chart = this.chart;
    const { seriesBlue, seriesUpFill, seriesDownFill } = seriesColors();
    switch (type) {
      case 'bar':
        return projectSeries(chart, chart.addSeries(BarSeries, { ...nativeOptions,
          upColor: this.colors.up, downColor: this.colors.downBorder ?? this.colors.down }),
        (point: CandlePoint): BarData<UTCTimestamp> => ({ ...point }));
      case 'line':
        return projectSeries(chart, chart.addSeries(LineSeries, { ...priceOptions, color: seriesBlue }), toClose);
      case 'area':
        return projectSeries(chart, chart.addSeries(AreaSeries, { ...priceOptions,
          lineColor: seriesBlue, topColor: seriesUpFill, bottomColor: seriesUpFill }), toClose);
      case 'baseline': {
        const series = chart.addSeries(BaselineSeries, { ...priceOptions,
          topLineColor: this.colors.up, bottomLineColor: this.colors.downBorder ?? this.colors.down,
          topFillColor1: seriesUpFill, topFillColor2: seriesUpFill,
          bottomFillColor1: seriesDownFill, bottomFillColor2: seriesDownFill,
        });
        this.baseline = series;
        return projectSeries(chart, series, toClose);
      }
      case 'volume':
      case 'candlestick':
        return;
    }
  }
}
