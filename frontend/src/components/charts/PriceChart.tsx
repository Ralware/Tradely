import { IndicatorPrimitive } from '../../indicators/primitive';
import { createSmcCalculator, supportsGapTimeframe } from '../../indicators/smc';
import { createMlmaCalculator } from '../../indicators/mlma';
import { preferencesPath, type Settings } from '../../indicators/preferences';
import { apiRequest } from '../../services/api';
import tokens from '../../styles/tokens.json';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  TickMarkType,
  createChart,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type MouseEventParams,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts';
import type { Candle, IndicatorSeriesRow, Market } from '../../types/api';
import { parseTimestampToEpochSeconds } from './liveCandleUtils';
import { reconcileCandles, type LiveCandleEntry } from './candleReconcile';
import { getCachedLiveCandles, liveEntry, setCachedLiveCandles } from './liveCandleStore';
import {
  ensureRangeIncludesLatest,
  syncChartSeries,
  type CandlePointColors,
  type ChartSyncState,
} from './chartSeriesSync';
import { analyticsViewStore } from '../../services/analyticsViewStore';
import { formatNumber } from '../../utils/format';
import { CurrentPriceMarker } from './CurrentPriceMarker';
import { CandleObservation } from './CandleCountdown';
import type { RangeLevel } from '../analysis/PriceRangeDashboard';
import { EmptyState } from '../common/States';
import { Button } from '../common/Button';
import { ChartDisplay, type ChartDisplayType } from './chartDisplay';
import './chartSurface.css';

export interface OverlayToggles {
  sma: boolean;
  ema: boolean;
  bollinger: boolean;
}

interface PriceChartProps {
  pendingLabel?: string;
  chartSummary: string;
  controls: ReactNode;
  placeholder?: ReactNode;
  notice?: ReactNode;
  candles: Candle[];
  series: IndicatorSeriesRow[] | null;
  overlays: OverlayToggles;
  advancedIndicators?: { smc: Settings; mlma: Settings };
  showRsi: boolean;
  showMacd: boolean;
  intraday?: boolean;
  instrumentId?: string;
  timeframe?: string;
  datasetScope?: string;
  symbol?: string;
  pricePrecision?: number | null;
  priceMinMove?: number | null;
  /** Provider's current in-progress candle, kept separate from completed analytics bars. */
  formingCandle?: Candle | null;
  /** Confirmed candles from the independent one-second poll. */
  polledCandles?: Candle[];
  /** Monotonic sequence of the polled response. */
  pollSequence?: number;
  market?: Market;
  height?: number;
  rangeLevels?: RangeLevel[];
  clockOffset?: number;
  marketStatus?: string;
  chartType?: ChartDisplayType;
  showVolume?: boolean;
  rangeDays?: number | 'all';
}

const NO_RANGE_LEVELS: RangeLevel[] = [];
const NO_CANDLES: Candle[] = [];

const CHART_COLORS = {
  background: tokens.chart.background,
  border: tokens.chart.border,
  grid: tokens.chart.grid,
  text: tokens.chart.axisText,
  priceReference: tokens.chart.seriesBlue,
  candleUp: tokens.chart.candleUp,
  candleDown: tokens.chart.candleDown,
  candleNeutral: tokens.chart.candleNeutral,
  sell: tokens.colors.red,
} as const;

const CHART_POINT_COLORS: CandlePointColors = {
  up: CHART_COLORS.candleUp,
  down: CHART_COLORS.candleDown,
  neutral: CHART_COLORS.candleNeutral,
  volumeUp: 'rgba(38, 139, 255, 0.28)',
  volumeDown: 'rgba(242, 242, 242, 0.28)',
  volumeNeutral: 'rgba(146, 146, 146, 0.28)',
};

const overlayGroups: Array<{
  key: keyof OverlayToggles;
  lines: Array<{ field: string; title: string; color: string; dashed?: boolean }>;
}> = [
  {
    key: 'sma',
    lines: [
      { field: 'sma_20', title: 'SMA 20', color: '#8EBEF5' },
      { field: 'sma_50', title: 'SMA 50', color: '#1685FF' },
      { field: 'sma_100', title: 'SMA 100', color: '#929292' },
      { field: 'sma_200', title: 'SMA 200', color: '#b9a8ff' },
    ],
  },
  {
    key: 'ema',
    lines: [
      { field: 'ema_20', title: 'EMA 20', color: '#6DB2FF' },
      { field: 'ema_50', title: 'EMA 50', color: '#1685FF' },
      { field: 'ema_100', title: 'EMA 100', color: '#f2c76e' },
      { field: 'ema_200', title: 'EMA 200', color: '#ff9dcc' },
    ],
  },
  {
    key: 'bollinger',
    lines: [
      { field: 'bb_upper', title: 'BB Upper', color: '#c1c1c1', dashed: true },
      { field: 'bb_mid', title: 'BB Mid', color: '#929292', dashed: true },
      { field: 'bb_lower', title: 'BB Lower', color: '#c1c1c1', dashed: true },
    ],
  },
];

function toSeconds(timestamp: string): UTCTimestamp | null {
  const seconds = parseTimestampToEpochSeconds(timestamp);
  return seconds === null ? null : (seconds as UTCTimestamp);
}

function numeric(value: number | string | null | undefined): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function seriesPoints(
  series: IndicatorSeriesRow[],
  field: string,
): Array<{ time: UTCTimestamp; value: number }> {
  return series.flatMap((row) => {
    const time = toSeconds(row.timestamp);
    const value = numeric(row[field]);
    return time === null || value === null ? [] : [{ time, value }];
  });
}

function fallbackPrecision(value: number | null | undefined): number {
  if (value === null || value === undefined || !Number.isFinite(value)) return 2;
  const magnitude = Math.abs(value);
  if (magnitude >= 1000) return 2;
  if (magnitude >= 1) return 4;
  if (magnitude >= 0.01) return 6;
  if (magnitude >= 0.0001) return 8;
  return 10;
}

const LOCAL_YEAR_FORMAT = new Intl.DateTimeFormat(undefined, {
  year: 'numeric',
});
const LOCAL_MONTH_FORMAT = new Intl.DateTimeFormat(undefined, {
  month: 'short',
});
const LOCAL_DAY_FORMAT = new Intl.DateTimeFormat(undefined, {
  day: '2-digit',
});
const LOCAL_TIME_FORMAT = new Intl.DateTimeFormat(undefined, {
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});
const LOCAL_TIME_SECONDS_FORMAT = new Intl.DateTimeFormat(undefined, {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
});
const LOCAL_STAMP_FORMAT = new Intl.DateTimeFormat(undefined, {
  dateStyle: 'medium',
  timeStyle: 'short',
});

function timeToDate(time: Time): Date | null {
  if (typeof time === 'number') {
    return new Date(time * 1000);
  }
  if (typeof time === 'string') {
    const parsed = Date.parse(time);
    return Number.isNaN(parsed) ? null : new Date(parsed);
  }
  if (typeof time === 'object' && time !== null) {
    return new Date(Date.UTC(time.year, time.month - 1, time.day));
  }
  return null;
}

function localTickMark(time: Time, tickMarkType: TickMarkType): string {
  const date = timeToDate(time);
  if (!date) return '';
  switch (tickMarkType) {
    case TickMarkType.Year:
      return LOCAL_YEAR_FORMAT.format(date);
    case TickMarkType.Month:
      return LOCAL_MONTH_FORMAT.format(date);
    case TickMarkType.DayOfMonth:
      return LOCAL_DAY_FORMAT.format(date);
    case TickMarkType.Time:
      return LOCAL_TIME_FORMAT.format(date);
    case TickMarkType.TimeWithSeconds:
      return LOCAL_TIME_SECONDS_FORMAT.format(date);
    default:
      return LOCAL_STAMP_FORMAT.format(date);
  }
}

function localTimeLabel(time: Time): string {
  const date = timeToDate(time);
  return date ? `${LOCAL_STAMP_FORMAT.format(date)}` : '';
}

function indicatorDigits(field: string, priceDigits: number): number {
  if (field === 'rsi_14') return 1;
  if (field === 'macd' || field === 'macd_signal' || field === 'macd_hist') return 6;
  return priceDigits;
}

export function PriceChart({
  chartSummary,
  pendingLabel,
  controls,
  placeholder,
  notice,
  candles,
  series,
  overlays,
  advancedIndicators,
  showRsi,
  showMacd,
  intraday = false,
  instrumentId = '',
  timeframe = '1d',
  datasetScope = '',
  symbol = '',
  pricePrecision = null,
  priceMinMove = null,
  formingCandle = null,
  polledCandles = NO_CANDLES,
  pollSequence = 0,
  market,
  height = 380,
  rangeLevels = NO_RANGE_LEVELS,
  clockOffset,
  marketStatus,
  chartType = 'candlestick',
  showVolume = true,
  rangeDays,
}: PriceChartProps) {
  const surfaceRef = useRef<HTMLDivElement>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const primitive = useRef<IndicatorPrimitive | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const rangeLines = useRef(new Map<string, { line: IPriceLine; price: number }>());
  const marker = useRef<CurrentPriceMarker | null>(null);
  const displayRef = useRef<ChartDisplay | null>(null);
  const appliedRange = useRef<{ key: string; days: number | 'all' } | null>(null);
  const [fullscreen, setFullscreen] = useState(false);
  const [fullscreenError, setFullscreenError] = useState('');
  const overlaySeriesRef = useRef(new Map<string, {
    line: ISeriesApi<'Line'>;
    source: IndicatorSeriesRow[] | null;
  }>());
  const rsiSeriesRef = useRef<ISeriesApi<'Line'> | null>(null);
  const macdSeriesRef = useRef<{
    histogram: ISeriesApi<'Histogram'>;
    macd: ISeriesApi<'Line'>;
    signal: ISeriesApi<'Line'>;
  } | null>(null);
  const chartSyncRef = useRef<ChartSyncState | null>(null);
  const diagnosticsSignatureRef = useRef('');
  const coverRef = useRef<HTMLSpanElement | null>(null);
  const changingSeries = useRef(false);
  const lastIdentity = useRef({ instrument: '', interval: '' });
  const cancelTransition = useCallback(() => {
    coverRef.current?.remove();
    coverRef.current = null;
  }, []);
  // Keep the header readout in sync with the crosshair and live candle.
  const [hoveredTime, setHoveredTime] = useState<UTCTimestamp | null>(null);
  const chartIdentity = `${instrumentId || symbol}\u0000${timeframe}\u0000${datasetScope}`;
  useEffect(() => {
    const update = () => {
      setFullscreen(document.fullscreenElement === surfaceRef.current);
      setFullscreenError('');
    };
    document.addEventListener('fullscreenchange', update);
    return () => document.removeEventListener('fullscreenchange', update);
  }, []);

  async function toggleFullscreen() {
    try {
      if (fullscreen) await document.exitFullscreen();
      else await surfaceRef.current?.requestFullscreen();
    } catch {
      setFullscreenError('Fullscreen is unavailable in this window.');
    }
  }
  const [cachedLiveState, setCachedLiveState] = useState<{
    key: string;
    entries: LiveCandleEntry[];
  } | null>(() => {
    const cached = getCachedLiveCandles(chartIdentity);
    return cached ? { key: chartIdentity, entries: cached } : null;
  });

  useEffect(() => {
    const cached = getCachedLiveCandles(chartIdentity);
    setCachedLiveState(cached ? { key: chartIdentity, entries: cached } : null);
  }, [chartIdentity]);

  const cachedLive = useMemo(
    () => (cachedLiveState?.key === chartIdentity ? cachedLiveState.entries : []),
    [cachedLiveState, chartIdentity],
  );

  const confirmed = useMemo(() => reconcileCandles({
    snapshotCandles: candles, polledCandles, interval: timeframe, market,
  }), [candles, polledCandles, timeframe, market]);
  const finalTail = useMemo(() => confirmed.latestFinalized ? [confirmed.latestFinalized] : [], [confirmed]);
  const live = useMemo(() => reconcileCandles({
    snapshotCandles: finalTail, formingCandle, cachedLive, interval: timeframe,
    market, now: Math.floor(Date.now() / 1000), pollSequence,
  }), [finalTail, formingCandle, cachedLive, timeframe, market, pollSequence]);
  const hasSnapshot = !placeholder;
  const chartCandles = useMemo(() => !hasSnapshot ? []
    : live.forming ? [...confirmed.candles, live.forming] : confirmed.candles,
    [confirmed, live.forming, hasSnapshot]);
  const smc = advancedIndicators?.smc;
  const mlma = advancedIndicators?.mlma;
  // Incremental calculators must start with empty state after a dataset switch.
  const smcScope = useMemo(() => ({ chartIdentity, settings: smc }), [chartIdentity, smc]);
  const smcCalculator = useMemo(() => smcScope.settings?.enabled
    ? createSmcCalculator(smcScope.settings, timeframe, market) : null, [smcScope, timeframe, market]);
  const smcResult = useMemo(() => smcCalculator?.(chartCandles) ?? null, [chartCandles, smcCalculator]);
  const settingsKey = mlma?.enabled ? [mlma.window, mlma.forecast, mlma.sigma].join(':') : '';
  const [kernel, setKernel] = useState<{ key: string; values: number[] } | null>(null);
  const [kernelError, setKernelError] = useState<string | null>(null);
  useEffect(() => {
    setKernelError(null);
    if (!settingsKey) return;
    const [window, forecast, sigma] = settingsKey.split(':').map(Number);
    const controller = new AbortController();
    void apiRequest<{ weights: number[] }>(preferencesPath + '/mlma/weights', {
      query: { window, forecast, sigma }, signal: controller.signal,
    }).then(result => {
      if (!controller.signal.aborted) setKernel({ key: settingsKey, values: result.weights });
    }).catch((error: Error) => {
      if (!controller.signal.aborted) setKernelError(error.message);
    });
    return () => controller.abort();
  }, [settingsKey]);
  const mlmaWindow = Number(mlma?.window);
  const mlmaSource = String(mlma?.source);
  const mlmaFactor = Number(mlma?.factor);
  const calculate = useMemo(() => settingsKey && kernel?.key === settingsKey
    ? createMlmaCalculator({ window: mlmaWindow, source: mlmaSource, factor: mlmaFactor }, kernel.values)
    : null, [settingsKey, kernel, mlmaWindow, mlmaSource, mlmaFactor]);
  const mlmaPoints = useMemo(() => calculate?.(chartCandles) ?? [], [calculate, chartCandles]);
  const indicatorsByTime = useMemo(() => {
    const rows = new Map<number, IndicatorSeriesRow>();
    for (const row of series ?? []) {
      const time = toSeconds(row.timestamp);
      if (time !== null) rows.set(time, row);
    }
    return rows;
  }, [series]);


  // Persist only the live tail. The next mount restores the forming bar until
  // the first poll/snapshot arrives; finalized history always comes from data.
  useEffect(() => {
    if (!chartCandles.length) return;
    const entries: LiveCandleEntry[] = chartCandles.slice(-3).map((candle) => liveEntry(
      {
        timestamp: candle.timestamp,
        open: candle.open,
        high: candle.high,
        low: candle.low,
        close: candle.close,
        volume: candle.volume,
        expected_close_at: candle.status === 'forming' ? formingCandle?.expected_close_at : undefined,
      },
      candle.time,
      candle.status,
      timeframe,
      pollSequence,
    ));
    setCachedLiveCandles(chartIdentity, entries);
  }, [chartCandles, formingCandle?.expected_close_at, chartIdentity, timeframe, pollSequence]);

  // Change-based, dev-only diagnostics. Never logs prices or user data.
  useEffect(() => {
    if (!import.meta.env.DEV) return;
    const diagnostics = live.diagnostics;
    const signature = JSON.stringify([
      diagnostics.snapshotCount,
      diagnostics.polledCount,
      diagnostics.latestFinalizedTime,
      diagnostics.formingTime,
      diagnostics.acceptedFinal,
      diagnostics.acceptedForming,
      diagnostics.rejected.length,
      diagnostics.replaced,
      diagnostics.discarded,
      diagnostics.retained,
      chartCandles.length,
    ]);
    if (signature === diagnosticsSignatureRef.current) return;
    diagnosticsSignatureRef.current = signature;
    console.debug('[candle-reconcile]', {
      instrument: instrumentId || symbol,
      timeframe,
      snapshotCount: diagnostics.snapshotCount,
      polledCount: diagnostics.polledCount,
      latestFinalized: diagnostics.latestFinalizedTime,
      forming: diagnostics.formingTime,
      accepted: { final: diagnostics.acceptedFinal, forming: diagnostics.acceptedForming },
      rejected: diagnostics.rejected.slice(-5),
      replaced: diagnostics.replaced,
      discarded: diagnostics.discarded,
      retained: diagnostics.retained,
      chartCount: chartCandles.length,
    });
  }, [live, chartCandles.length, instrumentId, symbol, timeframe]);

  const digits =
    typeof pricePrecision === 'number' && Number.isFinite(pricePrecision)
      ? Math.max(0, Math.min(12, Math.trunc(pricePrecision)))
      : fallbackPrecision(
        chartCandles.length ? chartCandles[chartCandles.length - 1].close : null,
      );
  const minMove =
    typeof priceMinMove === 'number' && Number.isFinite(priceMinMove) && priceMinMove > 0
      ? priceMinMove
      : 10 ** -digits;
  const latestCandle = chartCandles.length ? chartCandles[chartCandles.length - 1] : null;
  const hoveredCandle =
    hoveredTime === null
      ? null
      : chartCandles.find((candle) => candle.time === hoveredTime) ?? null;
  const displayCandle = hoveredCandle ?? latestCandle;

  // The chart is created once and kept alive across data changes. Timeframe
  // switches commit a new dataset to the existing canvas.
  useLayoutEffect(() => {
    const element = containerRef.current;
    if (!element) {
      return;
    }

    let width = Math.max(1, element.clientWidth);
    let height = Math.max(1, element.clientHeight);
    const ranges = rangeLines.current;
    const overlays = overlaySeriesRef.current;
    const chart: IChartApi = createChart(element, {
      width,
      height,
      layout: {
        background: { type: ColorType.Solid, color: CHART_COLORS.background },
        textColor: CHART_COLORS.text,
        fontSize: 11,
        fontFamily: 'Inter, ui-sans-serif, system-ui, sans-serif',
        attributionLogo: true,
      },
      grid: {
        vertLines: { color: CHART_COLORS.grid },
        horzLines: { color: CHART_COLORS.grid },
      },
      rightPriceScale: { borderColor: CHART_COLORS.border, scaleMargins: { top: 0.08, bottom: 0.08 } },
      localization: {
        timeFormatter: localTimeLabel,
      },
      timeScale: {
        borderColor: CHART_COLORS.border,
        timeVisible: intraday,
        secondsVisible: false,
        rightOffset: 4,
        lockVisibleTimeRangeOnResize: true,
        tickMarkFormatter: localTickMark,
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: tokens.chart.crosshair, width: 1, style: LineStyle.Dashed, labelBackgroundColor: tokens.chart.tooltip },
        horzLine: { color: tokens.chart.crosshair, width: 1, style: LineStyle.Dashed, labelBackgroundColor: tokens.chart.tooltip },
      },
    });

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: CHART_COLORS.candleUp,
      downColor: CHART_COLORS.candleDown,
      borderVisible: false,
      wickUpColor: CHART_COLORS.candleUp,
      wickDownColor: CHART_COLORS.candleDown,
      priceLineVisible: false,
      lastValueVisible: false,
    });

    const volumeSeries = chart.addSeries(
      HistogramSeries,
      {
        priceFormat: { type: 'volume' },
        priceScaleId: '',
        lastValueVisible: false,
        priceLineVisible: false,
      },
      0,
    );
    volumeSeries.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });

    chartRef.current = chart;
    const indicatorPrimitive = new IndicatorPrimitive();
    candleSeries.attachPrimitive(indicatorPrimitive);
    const priceMarker = new CurrentPriceMarker();
    candleSeries.attachPrimitive(priceMarker);
    marker.current = priceMarker;
    primitive.current = indicatorPrimitive;
    candleSeriesRef.current = candleSeries;
    displayRef.current = new ChartDisplay(chart, candleSeries, CHART_POINT_COLORS, volumeSeries);

    const handleCrosshair = (param: MouseEventParams) => {
      // `param.time` is absent when the pointer leaves the plot area, which is
      // exactly when the legend must fall back to the newest candle.
      setHoveredTime(typeof param.time === 'number' ? (param.time as UTCTimestamp) : null);
    };
    chart.subscribeCrosshairMove(handleCrosshair);

    let resizeFrame: number | null = null;
    const observer = new ResizeObserver(([entry]) => {
      const nextWidth = Math.floor(entry.contentRect.width);
      const nextHeight = Math.floor(entry.contentRect.height);
      if (resizeFrame !== null) cancelAnimationFrame(resizeFrame);
      if (!nextWidth || !nextHeight || (width === nextWidth && height === nextHeight)) {
        resizeFrame = null;
        return;
      }
      resizeFrame = requestAnimationFrame(() => {
        resizeFrame = null;
        width = nextWidth;
        height = nextHeight;
        changingSeries.current = true;
        try {
          chart.resize(width, height, true);
        } finally {
          changingSeries.current = false;
        }
      });
    });
    observer.observe(element);

    // Persist user zoom/scroll per instrument + timeframe so remounting the
    // workspace (navigation) restores the exact same viewport.
    let persistFrame: number | null = null;
    const persistVisibleRange = () => {
      if (changingSeries.current) return;
      const range = chart.timeScale().getVisibleLogicalRange();
      const { instrument, interval } = lastIdentity.current;
      if (!range || !instrument) return;
      if (persistFrame !== null) cancelAnimationFrame(persistFrame);
      const last = (chartSyncRef.current?.candles.length ?? 1) - 1;
      persistFrame = requestAnimationFrame(() => {
        persistFrame = null;
        analyticsViewStore.setRange(instrument, interval, { ...range, following: range.to >= last - 0.5 });
      });
    };
    chart.timeScale().subscribeVisibleLogicalRangeChange(persistVisibleRange);
    element.addEventListener('pointerdown', cancelTransition, true);
    element.addEventListener('wheel', cancelTransition, { capture: true, passive: true });
    document.addEventListener('visibilitychange', cancelTransition);
    return () => {
      cancelTransition();
      observer.disconnect();
      if (resizeFrame !== null) cancelAnimationFrame(resizeFrame);
      document.removeEventListener('visibilitychange', cancelTransition);
      element.removeEventListener('pointerdown', cancelTransition, true);
      element.removeEventListener('wheel', cancelTransition, true);
      if (persistFrame !== null) cancelAnimationFrame(persistFrame);
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(persistVisibleRange);
      chart.unsubscribeCrosshairMove(handleCrosshair);
      candleSeries.detachPrimitive(indicatorPrimitive);
      primitive.current = null;
      candleSeries.detachPrimitive(priceMarker);
      chart.remove();
      chartRef.current = null;
      chartSyncRef.current = null;
      candleSeriesRef.current = null;
      marker.current = null;
      ranges.clear();
      displayRef.current = null;
      appliedRange.current = null;
      overlays.clear();
      rsiSeriesRef.current = null;
      macdSeriesRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useLayoutEffect(() => {
    // Instrument-specific precision from the provider price scale; candle
    // values themselves are never rounded.
    displayRef.current?.setFormat({ type: 'price', precision: digits, minMove });
  }, [digits, minMove]);

  useLayoutEffect(() => {
    displayRef.current?.setType(chartType, chartSyncRef.current);
  }, [chartType]);

  useLayoutEffect(() => { displayRef.current?.setVolumeOverlay(showVolume); }, [showVolume]);

  useLayoutEffect(() => {
    const candleSeries = candleSeriesRef.current;
    if (!candleSeries) return;
    const byKey = new Map(rangeLevels.map((level) => [level.key, level]));
    const lines = rangeLines.current;
    for (const [key, entry] of lines) {
      if (!byKey.has(key)) {
        candleSeries.removePriceLine(entry.line);
        lines.delete(key);
      }
    }
    for (const level of rangeLevels) {
      const entry = lines.get(level.key);
      if (entry) {
        if (entry.price !== level.price) {
          entry.line.applyOptions({ price: level.price });
          entry.price = level.price;
        }
      } else {
        const line = candleSeries.createPriceLine({
          price: level.price, title: level.title, color: CHART_COLORS.priceReference,
          lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true,
        });
        lines.set(level.key, { line, price: level.price });
      }
    }
  }, [rangeLevels]);


  useLayoutEffect(() => { setHoveredTime(null); }, [chartIdentity]);

  useLayoutEffect(() => {
    chartRef.current?.timeScale().applyOptions({
      timeVisible: intraday,
      secondsVisible: false,
    });
  }, [intraday]);

  useLayoutEffect(() => {
    if (pendingLabel) cancelTransition();
  }, [pendingLabel, cancelTransition]);

  useLayoutEffect(() => {
    const chart = chartRef.current;
    const element = containerRef.current;
    const display = displayRef.current;
    if (!chart || !element || !display) return;
    const { candles: candleSeries, volumeSeries } = display;

    const previous = chartSyncRef.current;
    if (!chartCandles.length) {
      cancelTransition();
      if (!previous) return;
      chartSyncRef.current = null;
      lastIdentity.current = { instrument: '', interval: '' };
      candleSeries.setData([]);
      volumeSeries?.setData([]);
      return;
    }
    const changed = previous?.key !== chartIdentity;
    const timeScale = chart.timeScale();
    const previousRange = timeScale.getVisibleLogicalRange();
    const instrument = instrumentId || symbol;
    const animate = Boolean(previous && changed && !document.hidden
      && !window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    if (changed) cancelTransition();
    if (animate) {
      const cover = document.createElement('span');
      cover.className = 'chart-transition-cover';
      cover.setAttribute('aria-hidden', 'true');
      element.append(cover);
      const release = () => {
        cover.remove();
        if (coverRef.current === cover) coverRef.current = null;
      };
      coverRef.current = cover;
      cover.addEventListener('animationend', release, { once: true });
      cover.addEventListener('animationcancel', release, { once: true });
    }

    changingSeries.current = true;
    try {
      lastIdentity.current = { instrument, interval: timeframe };
      const synced = syncChartSeries({
        key: chartIdentity, candles: chartCandles, previous, candleSeries, volumeSeries,
        colors: CHART_POINT_COLORS, trendColors: smcResult?.colors,
      });
      chartSyncRef.current = synced;
      if (synced !== previous) {
        const counter = synced.mutation === 'update' ? 'incrementalUpdates' : 'seriesReplacements';
        element.dataset[counter] = String(Number(element.dataset[counter] ?? 0) + 1);
      }

      if (!changed) {
        const previousCount = previous?.candles.length ?? 0;
        if (synced !== previous && previousRange) {
          const appended = chartCandles.length > previousCount;
          const following = previousCount > 0 && previousRange.to >= previousCount - 1;
          if (appended) timeScale.setVisibleLogicalRange(following
            ? ensureRangeIncludesLatest(previousRange, chartCandles.length - 1) : previousRange);
        }
        return;
      }

      const last = chartCandles.length - 1;
      const saved = analyticsViewStore.getRange(instrument, timeframe);
      const target = saved?.following ? ensureRangeIncludesLatest(saved, last)
        : saved ?? { from: Math.max(0, last - 70), to: last + 4 };
      timeScale.setVisibleLogicalRange(target);
    } finally {
      changingSeries.current = false;
    }
  }, [cancelTransition, chartCandles, chartIdentity, instrumentId, timeframe, symbol, smcResult]);

  useLayoutEffect(() => {
    if (rangeDays === undefined) { appliedRange.current = null; return; }
    const axis = chartRef.current?.timeScale();
    const rows = chartSyncRef.current?.candles;
    if (!axis || !rows?.length || (appliedRange.current?.key === chartIdentity && appliedRange.current.days === rangeDays)) return;
    appliedRange.current = { key: chartIdentity, days: rangeDays };
    if (rangeDays === 'all') { axis.fitContent(); return; }
    const last = rows.length - 1;
    const start = rows[last].time - rangeDays * 86_400;
    const first = rows.findIndex(row => row.time >= start);
    axis.setVisibleLogicalRange({ from: Math.min(first, Math.max(0, last - 1)), to: last + 3 });
  }, [chartIdentity, rangeDays, chartCandles]);

  useLayoutEffect(() => {
    primitive.current?.set(chartCandles, mlmaPoints, smcResult?.drawings ?? [], mlma ?? {});
  }, [chartCandles, mlmaPoints, smcResult, mlma]);


  const { sma, ema, bollinger } = overlays;
  useLayoutEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const active = { sma, ema, bollinger };
    const enabled = overlayGroups.flatMap((group) => active[group.key] ? group.lines : []);
    const lines = overlaySeriesRef.current;
    for (const [field, entry] of lines) {
      if (enabled.some((line) => line.field === field)) continue;
      chart.removeSeries(entry.line);
      lines.delete(field);
    }
    for (const line of enabled) {
      let entry = lines.get(line.field);
      if (!entry) {
        if (!series?.length) continue;
        const api = chart.addSeries(LineSeries, {
          color: line.color,
          lineWidth: 1,
          lineStyle: line.dashed ? LineStyle.Dashed : LineStyle.Solid,
          priceLineVisible: false,
          lastValueVisible: false,
          title: line.title,
        }, 0);
        entry = { line: api, source: null };
        lines.set(line.field, entry);
      }
      if (entry.source === series) continue;
      entry.line.setData(series ? seriesPoints(series, line.field) : []);
      entry.source = series;
    }
  }, [sma, ema, bollinger, series]);

  useLayoutEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    if (!showRsi && rsiSeriesRef.current) {
      chart.removeSeries(rsiSeriesRef.current);
      rsiSeriesRef.current = null;
    }
    if (showRsi && !rsiSeriesRef.current && series?.length) {
      const rsi = chart.addSeries(LineSeries, {
        color: '#b9a8ff',
        lineWidth: 2,
        priceLineVisible: false,
        lastValueVisible: true,
        priceFormat: { type: 'price', precision: 1, minMove: 0.1 },
      }, chart.panes().length);
      for (const price of [70, 30]) {
        rsi.createPriceLine({ price, color: tokens.chart.crosshair, lineWidth: 1,
          lineStyle: LineStyle.Dashed, axisLabelVisible: false, title: '' });
      }
      rsi.priceScale().applyOptions({ scaleMargins: { top: 0.15, bottom: 0.15 } });
      rsi.getPane().setHeight(110);
      if (macdSeriesRef.current) chart.swapPanes(1, rsi.getPane().paneIndex());
      rsiSeriesRef.current = rsi;
    }
    rsiSeriesRef.current?.setData(series ? seriesPoints(series, 'rsi_14') : []);
  }, [series, showRsi]);

  useLayoutEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    if (!showMacd && macdSeriesRef.current) {
      const { histogram, macd, signal } = macdSeriesRef.current;
      chart.removeSeries(histogram);
      chart.removeSeries(macd);
      chart.removeSeries(signal);
      macdSeriesRef.current = null;
    }
    if (showMacd && !macdSeriesRef.current && series?.length) {
      const index = chart.panes().length;
      const histogram = chart.addSeries(HistogramSeries, {
        priceLineVisible: false,
        lastValueVisible: false,
        priceFormat: { type: 'price', precision: 3, minMove: 0.001 },
      }, index);
      const macd = chart.addSeries(LineSeries, {
        color: CHART_COLORS.priceReference, lineWidth: 2, priceLineVisible: false, lastValueVisible: false,
      }, index);
      const signal = chart.addSeries(LineSeries, {
        color: '#f2c76e', lineWidth: 1, priceLineVisible: false, lastValueVisible: false,
      }, index);
      histogram.getPane().setHeight(120);
      macdSeriesRef.current = { histogram, macd, signal };
    }
    const active = macdSeriesRef.current;
    if (!active) return;
    active.histogram.setData(series ? seriesPoints(series, 'macd_hist').map((point) => ({
      ...point, color: point.value >= 0 ? 'rgba(38, 139, 255, 0.5)' : 'rgba(240, 68, 68, 0.5)',
    })) : []);
    active.macd.setData(series ? seriesPoints(series, 'macd') : []);
    active.signal.setData(series ? seriesPoints(series, 'macd_signal') : []);
  }, [series, showMacd]);

  useLayoutEffect(() => {
    marker.current?.set({
      mode: 'live', candle: latestCandle, color: latestCandle ? smcResult?.colors.get(latestCandle.time) : undefined,
      forming: formingCandle, clockOffset, marketStatus,
    });
  }, [latestCandle, smcResult, formingCandle, clockOffset, marketStatus, chartIdentity]);

  const activeIndicatorLines = [
    ...overlayGroups.flatMap((group) => overlays[group.key] ? group.lines : []),
    ...(showRsi ? [{ field: 'rsi_14', title: 'RSI 14' }] : []),
    ...(showMacd ? [
      { field: 'macd', title: 'MACD' },
      { field: 'macd_signal', title: 'Signal' },
      { field: 'macd_hist', title: 'Histogram' },
    ] : []),
  ];
  const indicatorRow = displayCandle ? indicatorsByTime.get(displayCandle.time) : undefined;
  const indicatorValues = activeIndicatorLines.flatMap(({ field, title }) => {
    const value = numeric(indicatorRow?.[field]);
    return value === null ? [] : [{ field, title, value, digits: indicatorDigits(field, digits) }];
  });
  const mlmaPoint = displayCandle && mlma?.enabled
    ? mlmaPoints.find(point => point.time === displayCandle.time)
    : undefined;
  if (mlmaPoint && mlma) {
    const values = [
      { enabled: mlma.line, field: 'mlma', title: 'MLMA', value: mlmaPoint.value },
      { enabled: mlma.upperLine, field: 'mlma_upper', title: 'MLMA Upper', value: mlmaPoint.upper },
      { enabled: mlma.lowerLine, field: 'mlma_lower', title: 'MLMA Lower', value: mlmaPoint.lower },
    ];
    for (const { enabled, field, title, value } of values) {
      if (enabled && value !== null && Number.isFinite(value)) {
        indicatorValues.push({ field, title, value, digits });
      }
    }
  }

  return (
    <div ref={surfaceRef} className="analytics-chart-surface" data-chart-type={chartType}>
      <header className="chart-toolbar">
        <div className="chart-title flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-0.5">
          <h2 className="text-xs font-semibold text-terminal-text">Price Chart</h2>
          <span className="text-2xs text-terminal-muted">{chartSummary}</span>
          {pendingLabel && <span role="status" className="text-2xs text-terminal-muted">{pendingLabel}</span>}
        </div>
        <div role="group" aria-label="Candle and indicator values"
          className="chart-readout num">
          {displayCandle && (
            <div className="chart-ohlc flex items-center gap-2.5">
              <span className="whitespace-nowrap">O {formatNumber(displayCandle.open, digits)}</span>
              <span className="whitespace-nowrap">H {formatNumber(displayCandle.high, digits)}</span>
              <span className="whitespace-nowrap">L {formatNumber(displayCandle.low, digits)}</span>
              <span className="whitespace-nowrap">C {formatNumber(displayCandle.close, digits)}</span>
            </div>
          )}
          {indicatorValues.map(line => (
            <span key={line.field} className="whitespace-nowrap">
              <span className="font-medium">{line.title}</span>{' '}
              <span className="num">{formatNumber(line.value, line.digits)}</span>
            </span>
          ))}
        </div>
        <div className="chart-indicators flex flex-wrap items-center gap-1">
          {controls}
          {typeof document !== 'undefined' && document.fullscreenEnabled && <Button type="button" variant="ghost"
            onClick={toggleFullscreen} aria-pressed={fullscreen}>{fullscreen ? 'Exit chart fullscreen' : 'Fullscreen chart'}</Button>}
        </div>
      </header>
      <div className="chart-body px-1.5 py-1.5">
        {fullscreenError && <p className="text-2xs text-terminal-muted" role="status">{fullscreenError}</p>}
        {notice}
        <div className="chart-plot relative flex flex-col" style={{ maxHeight: height }}>
          <CandleObservation candle={hasSnapshot ? formingCandle : null}
            clockOffset={clockOffset} marketStatus={marketStatus} />
          <div ref={containerRef} className="relative min-h-0 w-full flex-1 overflow-hidden" aria-label="Price chart" />
          {placeholder ? <div className="chart-placeholder">{placeholder}</div>
            : chartCandles.length === 0 ? (
              <div className="chart-placeholder"><EmptyState title="No candles available" icon="chart" /></div>
            ) : null}
        </div>
        {hasSnapshot && smc?.enabled && smc.gaps && !supportsGapTimeframe(String(smc.timeframe), timeframe) && (
          <p className="px-1 py-1 text-2xs text-terminal-muted">SMC FVG is unavailable with this chart and gap timeframe combination.</p>
        )}
        {kernelError && <p role="alert" className="px-1 py-1 text-2xs text-terminal-red">MLMA: {kernelError}</p>}
      </div>
    </div>
  );
}
