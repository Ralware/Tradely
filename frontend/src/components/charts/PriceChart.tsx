import { IndicatorPrimitive } from '../../indicators/primitive';
import { createSmcCalculator, supportsGapTimeframe } from '../../indicators/smc';
import { createMlmaCalculator } from '../../indicators/mlma';
import { preferencesPath, type Settings } from '../../indicators/preferences';
import { apiRequest } from '../../services/api';
import tokens from '../../styles/tokens.json';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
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
import { cn, formatNumber } from '../../utils/format';
import { CandleCountdown } from './CandleCountdown';
import type { RangeLevel } from '../analysis/PriceRangeDashboard';
import { EmptyState } from '../common/States';

export interface OverlayToggles {
  sma: boolean;
  ema: boolean;
  bollinger: boolean;
}

interface PriceChartProps {
  chartSummary: string;
  controls: ReactNode;
  notice?: ReactNode;
  updating?: boolean;
  candles: Candle[];
  series: IndicatorSeriesRow[] | null;
  overlays: OverlayToggles;
  advancedIndicators?: { smc: Settings; mlma: Settings };
  showRsi: boolean;
  showMacd: boolean;
  intraday?: boolean;
  instrumentId?: string;
  timeframe?: string;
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
  /** Current-price marker only; never merged into candle OHLCV. */
  livePrice?: number | null;
  height?: number;
  rangeLevels?: RangeLevel[];
  clockOffset?: number;
  marketStatus?: string;
  exchangeTimezone?: string;
}

const NO_RANGE_LEVELS: RangeLevel[] = [];

const CHART_COLORS = {
  background: tokens.colors.bg,
  surface: tokens.colors.panel,
  border: tokens.colors.border,
  grid: tokens.chart.grid,
  text: tokens.colors.muted,
  accent: tokens.colors.accent,
  candleUp: tokens.chart.candleUp,
  candleDown: tokens.chart.candleDown,
  candleNeutral: tokens.chart.candleNeutral,
  sell: tokens.colors.red,
} as const;

const CHART_POINT_COLORS: CandlePointColors = {
  up: CHART_COLORS.candleUp,
  down: CHART_COLORS.candleDown,
  neutral: CHART_COLORS.candleNeutral,
  forming: CHART_COLORS.accent,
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

const IST_TIME_ZONE = 'Asia/Kolkata';
const IST_YEAR_FORMAT = new Intl.DateTimeFormat('en-IN', {
  timeZone: IST_TIME_ZONE,
  year: 'numeric',
});
const IST_MONTH_FORMAT = new Intl.DateTimeFormat('en-IN', {
  timeZone: IST_TIME_ZONE,
  month: 'short',
});
const IST_DAY_FORMAT = new Intl.DateTimeFormat('en-IN', {
  timeZone: IST_TIME_ZONE,
  day: '2-digit',
});
const IST_TIME_FORMAT = new Intl.DateTimeFormat('en-IN', {
  timeZone: IST_TIME_ZONE,
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});
const IST_TIME_SECONDS_FORMAT = new Intl.DateTimeFormat('en-IN', {
  timeZone: IST_TIME_ZONE,
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
});
const IST_STAMP_FORMAT = new Intl.DateTimeFormat('en-IN', {
  timeZone: IST_TIME_ZONE,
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

function istTickMark(time: Time, tickMarkType: TickMarkType): string {
  const date = timeToDate(time);
  if (!date) return '';
  switch (tickMarkType) {
    case TickMarkType.Year:
      return IST_YEAR_FORMAT.format(date);
    case TickMarkType.Month:
      return IST_MONTH_FORMAT.format(date);
    case TickMarkType.DayOfMonth:
      return IST_DAY_FORMAT.format(date);
    case TickMarkType.Time:
      return IST_TIME_FORMAT.format(date);
    case TickMarkType.TimeWithSeconds:
      return IST_TIME_SECONDS_FORMAT.format(date);
    default:
      return IST_STAMP_FORMAT.format(date);
  }
}

function istTimeLabel(time: Time): string {
  const date = timeToDate(time);
  return date ? `${IST_STAMP_FORMAT.format(date)} IST` : '';
}

function indicatorDigits(field: string, priceDigits: number): number {
  if (field === 'rsi_14') return 1;
  if (field === 'macd' || field === 'macd_signal' || field === 'macd_hist') return 6;
  return priceDigits;
}

export function PriceChart({
  chartSummary,
  controls,
  notice,
  updating = false,
  candles,
  series,
  overlays,
  advancedIndicators,
  showRsi,
  showMacd,
  intraday = false,
  instrumentId = '',
  timeframe = '1d',
  symbol = '',
  pricePrecision = null,
  priceMinMove = null,
  formingCandle = null,
  polledCandles = [],
  pollSequence = 0,
  market,
  livePrice = null,
  height = 380,
  rangeLevels = NO_RANGE_LEVELS,
  clockOffset,
  marketStatus,
  exchangeTimezone,
}: PriceChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const primitive = useRef<IndicatorPrimitive | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const rangeLines = useRef(new Map<string, { line: IPriceLine; price: number }>());
  const [axisCoordinate, setAxisCoordinate] = useState<number | null>(null);
  const livePriceLineRef = useRef<IPriceLine | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null);
  const overlaySeriesRef = useRef<ISeriesApi<'Line'>[]>([]);
  const indicatorSeriesRef = useRef<Array<ISeriesApi<'Line'> | ISeriesApi<'Histogram'>>>([]);
  const activeTimeframeRef = useRef<string | null>(null);
  const activeSymbolRef = useRef<string | null>(null);
  const timeRangeAnimationRef = useRef<number | null>(null);
  const chartSyncRef = useRef<ChartSyncState | null>(null);
  const diagnosticsSignatureRef = useRef('');
  const identityRef = useRef<string>('');
  identityRef.current = instrumentId || symbol;
  const timeframeRef = useRef(timeframe);
  timeframeRef.current = timeframe;
  // Keep the header readout in sync with the crosshair and live candle.
  const [hoveredTime, setHoveredTime] = useState<UTCTimestamp | null>(null);
  const chartIdentity = `${instrumentId || symbol}\u0000${timeframe}`;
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
  const chartCandles = useMemo(() => live.forming ? [...confirmed.candles, live.forming] : confirmed.candles,
    [confirmed, live.forming]);
  const smc = advancedIndicators?.smc;
  const mlma = advancedIndicators?.mlma;
  const smcCalculator = useMemo(() => smc?.enabled ? createSmcCalculator(smc, timeframe, market) : null,
    [smc, timeframe, market, chartIdentity]);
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
  // switches only replace series data, so the canvas never unmounts or flashes.
  useEffect(() => {
    const element = containerRef.current;
    if (!element) {
      return;
    }

    const chart: IChartApi = createChart(element, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: CHART_COLORS.background },
        textColor: CHART_COLORS.text,
        fontSize: 11,
        fontFamily: 'Inter, ui-sans-serif, system-ui, sans-serif',
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: CHART_COLORS.grid },
        horzLines: { color: CHART_COLORS.grid },
      },
      rightPriceScale: { borderColor: CHART_COLORS.border, scaleMargins: { top: 0.08, bottom: 0.08 } },
      localization: {
        timeFormatter: istTimeLabel,
      },
      timeScale: {
        borderColor: CHART_COLORS.border,
        timeVisible: intraday,
        secondsVisible: false,
        rightOffset: 4,
        lockVisibleTimeRangeOnResize: true,
        tickMarkFormatter: istTickMark,
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: tokens.chart.crosshair, width: 1, style: LineStyle.Dashed, labelBackgroundColor: CHART_COLORS.surface },
        horzLine: { color: tokens.chart.crosshair, width: 1, style: LineStyle.Dashed, labelBackgroundColor: CHART_COLORS.surface },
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
    primitive.current = indicatorPrimitive;
    candleSeriesRef.current = candleSeries;
    volumeSeriesRef.current = volumeSeries;

    const handleCrosshair = (param: MouseEventParams) => {
      // `param.time` is absent when the pointer leaves the plot area, which is
      // exactly when the legend must fall back to the newest candle.
      setHoveredTime(typeof param.time === 'number' ? (param.time as UTCTimestamp) : null);
    };
    chart.subscribeCrosshairMove(handleCrosshair);

    // Persist user zoom/scroll per instrument + timeframe so remounting the
    // workspace (navigation) restores the exact same viewport.
    let persistFrame: number | null = null;
    const persistVisibleRange = () => {
      if (persistFrame !== null) return;
      persistFrame = requestAnimationFrame(() => {
        persistFrame = null;
        const range = chartRef.current?.timeScale().getVisibleLogicalRange();
        const identity = identityRef.current;
        if (!range || !identity) return;
        analyticsViewStore.setRange(identity, timeframeRef.current, {
          from: range.from,
          to: range.to,
        });
      });
    };
    chart.timeScale().subscribeVisibleLogicalRangeChange(persistVisibleRange);

    return () => {
      if (timeRangeAnimationRef.current !== null) {
        cancelAnimationFrame(timeRangeAnimationRef.current);
        timeRangeAnimationRef.current = null;
      }
      if (persistFrame !== null) {
        cancelAnimationFrame(persistFrame);
        persistFrame = null;
      }
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(persistVisibleRange);
      chart.unsubscribeCrosshairMove(handleCrosshair);
      candleSeries.detachPrimitive(indicatorPrimitive);
      primitive.current = null;
      chart.remove();
      chartRef.current = null;
      chartSyncRef.current = null;
      candleSeriesRef.current = null;
      livePriceLineRef.current = null;
      rangeLines.current.clear();
      volumeSeriesRef.current = null;
      overlaySeriesRef.current = [];
      indicatorSeriesRef.current = [];
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    // Instrument-specific precision from the provider price scale; candle
    // values themselves are never rounded.
    candleSeriesRef.current?.applyOptions({
      priceFormat: { type: 'price', precision: digits, minMove },
    });
  }, [digits, minMove]);

  useEffect(() => {
    const candleSeries = candleSeriesRef.current;
    if (!candleSeries) return;
    const currentPrice = livePrice ?? latestCandle?.close;
    setAxisCoordinate(currentPrice == null ? null : candleSeries.priceToCoordinate(currentPrice));
    if (typeof currentPrice !== 'number' || !Number.isFinite(currentPrice) || currentPrice <= 0) {
      if (livePriceLineRef.current) {
        candleSeries.removePriceLine(livePriceLineRef.current);
        livePriceLineRef.current = null;
      }
      return;
    }
    if (livePriceLineRef.current) {
      livePriceLineRef.current.applyOptions({ price: currentPrice });
      return;
    }
    livePriceLineRef.current = candleSeries.createPriceLine({
      price: currentPrice,
      color: CHART_COLORS.accent,
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      axisLabelVisible: true,
      title: '',
    });
  }, [livePrice, latestCandle, digits]);

  useEffect(() => {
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
          price: level.price, title: level.title, color: CHART_COLORS.accent,
          lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true,
        });
        lines.set(level.key, { line, price: level.price });
      }
    }
  }, [rangeLevels]);


  useEffect(() => {
    setHoveredTime(null);
  }, [symbol, timeframe]);

  useEffect(() => {
    chartRef.current?.timeScale().applyOptions({
      timeVisible: intraday,
      secondsVisible: false,
    });
  }, [intraday]);

  useEffect(() => {
    const chart = chartRef.current;
    const candleSeries = candleSeriesRef.current;
    const volumeSeries = volumeSeriesRef.current;
    if (!chart || !candleSeries || !volumeSeries || chartCandles.length === 0) {
      return;
    }

    if (timeRangeAnimationRef.current !== null) {
      cancelAnimationFrame(timeRangeAnimationRef.current);
      timeRangeAnimationRef.current = null;
    }
    const timeframeChanged =
      activeTimeframeRef.current !== null && activeTimeframeRef.current !== timeframe;
    const symbolChanged =
      activeSymbolRef.current !== null && activeSymbolRef.current !== symbol;
    const firstLoad = activeTimeframeRef.current === null;
    activeTimeframeRef.current = timeframe;
    activeSymbolRef.current = symbol;
    const timeScale = chart.timeScale();
    const previousRange = timeScale.getVisibleLogicalRange();
    const storedRange = analyticsViewStore.getRange(instrumentId || symbol, timeframe);
    const previousCount = chartSyncRef.current?.candles.length ?? 0;

    chartSyncRef.current = syncChartSeries({
      key: chartIdentity,
      candles: chartCandles,
      previous: chartSyncRef.current,
      candleSeries,
      volumeSeries,
      colors: CHART_POINT_COLORS,
      trendColors: smcResult?.colors,
    });

    // A routine refresh appends bars at the same logical indices, so keep the
    // user's zoom and scroll position instead of snapping back to fitContent.
    // If the user was parked on the right edge, shift the window by the number
    // of appended bars so the newest completed/forming bars stay visible.
    if (!firstLoad && !timeframeChanged && !symbolChanged) {
      if (previousRange) {
        const appended = chartCandles.length > previousCount;
        const wasAtRightEdge = previousCount > 0 && previousRange.to >= previousCount - 1;
        timeScale.setVisibleLogicalRange(
          appended && wasAtRightEdge
            ? ensureRangeIncludesLatest(previousRange, chartCandles.length - 1)
            : previousRange,
        );
      }
      return;
    }

    // Returning to a previously-viewed instrument/timeframe restores the exact
    // viewport the user left, but never hides the newest completed/forming bar.
    if (storedRange) {
      timeScale.setVisibleLogicalRange(
        ensureRangeIncludesLatest(storedRange, chartCandles.length - 1),
      );
      return;
    }

    const lastIndex = chartCandles.length - 1;
    timeScale.setVisibleLogicalRange({
      from: Math.max(0, lastIndex - 70),
      to: lastIndex + 4,
    });

    const targetRange = timeScale.getVisibleLogicalRange();
    if (!timeframeChanged || !previousRange || !targetRange) {
      return;
    }

    const targetSpan = targetRange.to - targetRange.from;
    const visibleSpan = Math.min(previousRange.to - previousRange.from, targetSpan);
    const startRange = {
      from: targetRange.to - visibleSpan,
      to: targetRange.to,
    };
    timeScale.setVisibleLogicalRange(startRange);

    const duration = 360;
    let animationStart: number | null = null;
    const animateRange = (now: number) => {
      animationStart ??= now;
      const progress = Math.min(1, (now - animationStart) / duration);
      const eased = progress < 0.5
        ? 4 * progress * progress * progress
        : 1 - Math.pow(-2 * progress + 2, 3) / 2;
      timeScale.setVisibleLogicalRange({
        from: startRange.from + (targetRange.from - startRange.from) * eased,
        to: startRange.to + (targetRange.to - startRange.to) * eased,
      });

      if (progress < 1) {
        timeRangeAnimationRef.current = requestAnimationFrame(animateRange);
      } else {
        timeRangeAnimationRef.current = null;
      }
    };
    timeRangeAnimationRef.current = requestAnimationFrame(animateRange);
  }, [chartCandles, instrumentId, timeframe, symbol, smcResult]);

  useEffect(() => {
    primitive.current?.set(chartCandles, mlmaPoints, smcResult?.drawings ?? [], mlma ?? {});
  }, [chartCandles, mlmaPoints, smcResult, mlma]);


  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) {
      return;
    }
    for (const overlaySeries of overlaySeriesRef.current) {
      chart.removeSeries(overlaySeries);
    }
    overlaySeriesRef.current = [];
    if (!series || series.length === 0) {
      return;
    }
    for (const group of overlayGroups) {
      if (!overlays[group.key]) {
        continue;
      }
      for (const line of group.lines) {
        const overlaySeries = chart.addSeries(
          LineSeries,
          {
            color: line.color,
            lineWidth: 1,
            lineStyle: line.dashed ? LineStyle.Dashed : LineStyle.Solid,
            priceLineVisible: false,
            lastValueVisible: false,
            title: line.title,
          },
          0,
        );
        overlaySeries.setData(seriesPoints(series, line.field));
        overlaySeriesRef.current.push(overlaySeries);
      }
    }
  }, [overlays, series]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) {
      return;
    }
    for (const indicatorSeries of indicatorSeriesRef.current) {
      chart.removeSeries(indicatorSeries);
    }
    indicatorSeriesRef.current = [];
    while (chart.panes().length > 1) {
      chart.removePane(chart.panes().length - 1);
    }
    if (!series || series.length === 0) {
      return;
    }

    let paneIndex = 1;

    if (showRsi) {
      const rsiSeries = chart.addSeries(
        LineSeries,
        {
          color: '#b9a8ff',
          lineWidth: 2,
          priceLineVisible: false,
          lastValueVisible: true,
          priceFormat: { type: 'price', precision: 1, minMove: 0.1 },
        },
        paneIndex,
      );
      rsiSeries.setData(seriesPoints(series, 'rsi_14'));
      for (const level of [70, 30]) {
          rsiSeries.createPriceLine({
          price: level,
              color: tokens.chart.crosshair,
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: false,
          title: '',
        });
      }
      rsiSeries.priceScale().applyOptions({ scaleMargins: { top: 0.15, bottom: 0.15 } });
      chart.panes()[paneIndex]?.setHeight(110);
      indicatorSeriesRef.current.push(rsiSeries);
      paneIndex += 1;
    }

    if (showMacd) {
      const histogram = chart.addSeries(
        HistogramSeries,
        {
          priceLineVisible: false,
          lastValueVisible: false,
          priceFormat: { type: 'price', precision: 3, minMove: 0.001 },
        },
        paneIndex,
      );
      histogram.setData(
        series.flatMap((row) => {
          const time = toSeconds(row.timestamp);
          const value = numeric(row.macd_hist);
          if (time === null || value === null) {
            return [];
          }
          return [
              { time, value, color: value >= 0 ? 'rgba(38, 139, 255, 0.5)' : 'rgba(240, 68, 68, 0.5)' },
          ];
        }),
      );

      const macdLine = chart.addSeries(
        LineSeries,
        { color: CHART_COLORS.accent, lineWidth: 2, priceLineVisible: false, lastValueVisible: false },
        paneIndex,
      );
      macdLine.setData(seriesPoints(series, 'macd'));

      const signalLine = chart.addSeries(
        LineSeries,
        { color: '#f2c76e', lineWidth: 1, priceLineVisible: false, lastValueVisible: false },
        paneIndex,
      );
      signalLine.setData(seriesPoints(series, 'macd_signal'));

      chart.panes()[paneIndex]?.setHeight(120);
      indicatorSeriesRef.current.push(histogram, macdLine, signalLine);
    }
  }, [series, showRsi, showMacd]);

  useEffect(() => {
    chartRef.current?.applyOptions({
      timeScale: { timeVisible: intraday, secondsVisible: false },
    });
  }, [intraday]);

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
    <>
      <header className="grid items-center gap-x-3 gap-y-1.5 border-b border-terminal-border px-3 py-1.5 sm:grid-cols-[max-content_minmax(0,1fr)] lg:grid-cols-[minmax(max-content,1fr)_minmax(0,2fr)_minmax(max-content,1fr)]">
        <div className="flex items-baseline gap-2">
          <h2 className="text-xs font-semibold text-terminal-text">Price Chart</h2>
          <span className="text-2xs text-terminal-muted">{chartSummary}</span>
        </div>
        <div role="group" aria-label="Candle and indicator values"
          className="order-last flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-2xs text-white sm:col-span-2 lg:order-none lg:col-span-1 lg:justify-center">
          {displayCandle && (
            <div className="num flex flex-wrap items-center gap-x-2.5 gap-y-1">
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
        <div className="flex flex-wrap items-center gap-1 sm:justify-self-end">{controls}</div>
      </header>
      <div className={cn('px-1.5 py-1.5 transition-opacity duration-300', updating ? 'opacity-80' : 'opacity-100')}>
        {notice}
        <div className="relative flex flex-col" style={{ height }}>
          <CandleCountdown
            candle={formingCandle} price={livePrice ?? formingCandle?.close ?? null} digits={digits} timeframe={timeframe}
            clockOffset={clockOffset} marketStatus={marketStatus} exchangeTimezone={exchangeTimezone}
            coordinate={axisCoordinate}
          />
          <div ref={containerRef} className="min-h-0 w-full flex-1" aria-label="Price chart" />
          {smc?.enabled && smc.gaps && !supportsGapTimeframe(String(smc.timeframe), timeframe) && <p className="text-xs text-terminal-muted">SMC FVG is unavailable with this chart and gap timeframe combination.</p>}
          {kernelError && <p role="alert" className="text-xs text-terminal-red">MLMA: {kernelError}</p>}
          {candles.length === 0 && (
            <div className="absolute inset-0 flex items-center justify-center bg-terminal-bg/80">
              <EmptyState title="No candles available" icon="chart" />
            </div>
          )}
        </div>
      </div>
    </>
  );
}
