import { ColorType, LineStyle, type IChartApi, type ISeriesApi, type SeriesType } from 'lightweight-charts';
import { subscribeTheme, themePalette, tokens } from '../../styles/theme';
import type { CandlePointColors } from './chartSeriesSync';

export type ChartSurface = 'chart' | 'panel';

/** Theme-dependent layout/grid/scale/crosshair options applied on creation and on theme change. */
export function chartThemeOptions(surface: ChartSurface = 'chart') {
  const { chart } = themePalette();
  return {
    layout: {
      background: { type: ColorType.Solid as const, color: surface === 'panel' ? chart.panel : chart.background },
      textColor: chart.axisText,
    },
    // TradingView draws its chart grid as sparse dotted lines.
    grid: {
      vertLines: { color: chart.grid, style: LineStyle.Dotted },
      horzLines: { color: chart.grid, style: LineStyle.Dotted },
    },
    leftPriceScale: { borderColor: chart.border },
    rightPriceScale: { borderColor: chart.border },
    timeScale: { borderColor: chart.border },
    crosshair: {
      vertLine: { color: chart.crosshair, labelBackgroundColor: chart.tooltip },
      horzLine: { color: chart.crosshair, labelBackgroundColor: chart.tooltip },
    },
  };
}

type ThemedSeries = ISeriesApi<SeriesType>;

/** Re-color candle/bar series in place. Data-provided colors are refreshed by each chart's data sync. */
export function applyChartTheme(chart: IChartApi, surface: ChartSurface = 'chart'): void {
  chart.applyOptions(chartThemeOptions(surface));
  const { chart: colors } = themePalette();
  for (const pane of chart.panes()) {
    for (const series of pane.getSeries() as ThemedSeries[]) {
      const type = series.seriesType();
      if (type === 'Candlestick') {
        series.applyOptions({
          upColor: colors.candleUp, downColor: colors.candleDown,
          wickUpColor: colors.candleUp, wickDownColor: colors.candleDownBorder,
          borderUpColor: colors.candleUp, borderDownColor: colors.candleDownBorder,
        });
      } else if (type === 'Bar') {
        series.applyOptions({ upColor: colors.candleUp, downColor: colors.candleDownBorder });
      }
    }
  }
}

/** Subscribe a chart to theme changes; returns an unsubscribe function. */
export function subscribeChartTheme(chart: IChartApi, surface: ChartSurface = 'chart'): () => void {
  return subscribeTheme(() => applyChartTheme(chart, surface));
}

/** Candle/volume colors whose property reads always reflect the active theme (safe as a module constant). */
export function dynamicPointColors(): CandlePointColors {
  const keys = ['up', 'down', 'downBorder', 'neutral', 'volumeUp', 'volumeDown', 'volumeNeutral'] as const;
  return new Proxy({} as CandlePointColors, {
    get: (_target, key: string) => {
      const chart = tokens.chart;
      if (key === 'up') return chart.candleUp;
      if (key === 'down') return chart.candleDown;
      if (key === 'downBorder') return chart.candleDownBorder;
      if (key === 'neutral') return chart.candleNeutral;
      if (key === 'volumeUp') return chart.volumeUp;
      if (key === 'volumeDown') return chart.volumeDown;
      if (key === 'volumeNeutral') return chart.volumeNeutral;
      return undefined;
    },
    ownKeys: () => [...keys],
    getOwnPropertyDescriptor: (_t, key) => ({ enumerable: true, configurable: true, get: () => (_t as unknown as Record<string, string>)[key as string] }),
  });
}
