import { exactTimeIndex, lowerBound } from '../../utils/timeIndex';
import { useCallback, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type Ref } from 'react';
import {
  CandlestickSeries, ColorType, CrosshairMode, HistogramSeries, LineStyle, createChart,
  type IChartApi, type IPaneApi, type ISeriesApi, type Logical, type MouseEventParams, type Time, type TickMarkType, type UTCTimestamp,
} from 'lightweight-charts';
import type { Candle, Market, PriceMetadata } from '../../types/api';
import type { Settings } from '../../indicators/preferences';
import { researchIndicators } from '../../indicators/researchRegistry';
import { IndicatorPrimitive } from '../../indicators/primitive';
import { SqueezeMarkers, SuperTrendPrimitive } from '../../indicators/researchPrimitives';
import { supportsGapTimeframe } from '../../indicators/periods';
import type { SqueezePoint } from '../../indicators/squeezeMomentum';
import { minMoveFromMetadata, pricePrecisionFor } from '../../utils/precision';
import { formatNumber } from '../../utils/format';
import { isIntradayInterval, tvInterval } from '../../utils/timeframes';
import { tokens } from '../../styles/theme';
import { CurrentPriceMarker } from './CurrentPriceMarker';
import { dynamicPointColors, subscribeChartTheme } from './chartTheme';
import { parseTimestampToEpochSeconds } from './liveCandleUtils';
import type { ReconciledCandle } from './candleReconcile';
import { syncChartSeries, type ChartSyncState, type LogicalRange } from './chartSeriesSync';
import { readSuperView, saveSuperView } from '../../services/superViewStore';
import { ChartDisplay, type ChartDisplayType } from './chartDisplay';
import type { DrawingSurface } from './drawing/DrawingPrimitive';
import { studyValueFormat, useOptionalIndicatorSeries, type OptionalIndicatorChartOptions } from '../../hooks/useOptionalIndicatorSeries';

export type ResearchSource =
  | { mode: 'live'; candles: ReconciledCandle[]; forming: Candle | null; clockOffset?: number; marketStatus?: string }
  | { mode: 'replay'; candles: ReconciledCandle[] };

export interface ResearchChartControls {
  fit: () => void;
  followReplay: () => void;
  goTo: (time: number) => boolean;
  showRange: (since: number) => void;
}

interface Props {
  ref: Ref<ResearchChartControls>;
  source: ResearchSource;
  /** Changes when instrument or timeframe changes; mode-only changes keep the same context. */
  contextKey: string;
  viewKey: string;
  instrument: string;
  /** Instrument display name (TradingView legend line 1, bold). */
  title?: string;
  /** Instrument symbol, used for the legend badge. */
  symbol?: string;
  timeframe: string;
  market: Market;
  exchange: string;
  metadata?: PriceMetadata | null;
  timezone: string;
  grid: boolean;
  smc: Settings;
  squeeze: Settings;
  selecting: boolean;
  onSelectStart: (time: number | null) => void;
  onReplayFollow: (following: boolean) => void;
  onOlder: () => void;
  chartType?: ChartDisplayType;
  onDrawingSurface?: (surface: DrawingSurface | null) => void;
  indicatorOptions?: OptionalIndicatorChartOptions;
}
const palette = dynamicPointColors();
const emptySqueeze: readonly SqueezePoint[] = [];

const normalCrosshair = () => ({
  mode: CrosshairMode.Normal,
  vertLine: { color: tokens.chart.crosshair, style: LineStyle.Dashed, width: 1 as const,
    visible: true, labelVisible: true, labelBackgroundColor: tokens.chart.tooltip },
  horzLine: { color: tokens.chart.crosshair, style: LineStyle.Dashed, width: 1 as const,
    visible: true, labelVisible: true, labelBackgroundColor: tokens.chart.tooltip },
});
const selectionCrosshair = () => ({
  mode: CrosshairMode.Magnet,
  vertLine: { color: tokens.colors.text, style: LineStyle.Solid, width: 3 as const,
    visible: true, labelVisible: true, labelBackgroundColor: tokens.chart.tooltip },
  horzLine: { visible: false, labelVisible: false },
});

function storedViewport(key: string, candles: readonly ReconciledCandle[]): LogicalRange | null {
  try {
    const value = JSON.parse(localStorage.getItem('tradely.superview.viewport.' + key) ?? 'null') as {
      range: LogicalRange; anchor: number; index: number;
    } | null;
    if (!value || !Number.isFinite(value.range?.from) || !Number.isFinite(value.range?.to) || !Number.isFinite(value.index)) return null;
    const index = exactTimeIndex(candles, value.anchor);
    if (index < 0) return null;
    const offset = index - value.index;
    return { from: value.range.from + offset, to: value.range.to + offset };
  } catch { return null; }
}

function saveViewport(key: string, range: LogicalRange, candles: readonly ReconciledCandle[]) {
  const index = Math.max(0, Math.min(candles.length - 1, Math.floor(range.from)));
  try {
    localStorage.setItem('tradely.superview.viewport.' + key, JSON.stringify({ range, anchor: candles[index].time, index }));
  } catch { /* Optional. */ }
}

export function ResearchChart({
  ref, source, contextKey, viewKey, instrument, title, symbol, timeframe, market, exchange, metadata, timezone, grid, smc, squeeze, selecting, onSelectStart, onReplayFollow, onOlder,
  chartType = 'candlestick', onDrawingSurface, indicatorOptions,
}: Props) {
  const container = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi>(null);
  const displayRef = useRef<ChartDisplay>(null);
  const squeezeSeries = useRef<{ histogram: ISeriesApi<'Histogram'>; markers: SqueezeMarkers; pane: IPaneApi<Time> }>(null);
  const smcOverlay = useRef<IndicatorPrimitive>(null);
  const trendOverlay = useRef<SuperTrendPrimitive>(null);
  const marker = useRef<CurrentPriceMarker>(null);
  const sync = useRef<ChartSyncState | null>(null);
  const squeezed = useRef<{ key: string; points: readonly SqueezePoint[]; settings: Settings }>(null);
  const callbacks = useRef({ onSelectStart, onReplayFollow, onOlder, selecting, viewKey, mode: source.mode });
  callbacks.current = { onSelectStart, onReplayFollow, onOlder, selecting, viewKey, mode: source.mode };
  const drawingCallback = useRef(onDrawingSurface);
  drawingCallback.current = onDrawingSurface;
  const changing = useRef(false);
  const viewport = useRef<'follow' | 'manual'>('follow');
  const initialized = useRef('');
  const wasSession = useRef(false);
  const readout = useRef<ReadoutHandle>(null);
  const { candles } = source;
  const latest = candles.at(-1) ?? null;
  const digits = pricePrecisionFor(latest?.close, metadata);

  const publishRange = useCallback((range: LogicalRange | null) => {
    const element = container.current;
    if (!element || !range) return;
    element.dataset.visibleFrom = range.from.toFixed(3);
    element.dataset.visibleTo = range.to.toFixed(3);
  }, []);

  /** Publishes both logical indices (for navigation tests) and timestamps (resize). */
  const publishAxis = useCallback((axis: ReturnType<IChartApi['timeScale']>) => {
    publishRange(axis.getVisibleLogicalRange());
    const times = axis.getVisibleRange();
    const element = container.current;
    if (!element || !times) return;
    element.dataset.newest = String((sync.current?.candles.length ?? 0) - 1);
    const rows = sync.current?.candles;
    if (rows?.length) {
      element.dataset.firstTime = String(rows[0].time);
      element.dataset.lastTime = String(rows[rows.length - 1].time);
    }
    const stamp = (value: unknown) => typeof value === 'number' ? String(value)
      : value && typeof value === 'object' ? `${(value as { year: number }).year}-${(value as { month: number }).month}-${(value as { day: number }).day}`
        : '';
    element.dataset.visibleTimeFrom = stamp(times.from);
    element.dataset.visibleTimeTo = stamp(times.to);
  }, [publishRange]);

  const setViewport = useCallback((mode: 'follow' | 'manual') => {
    viewport.current = mode;
    if (container.current) container.current.dataset.viewport = mode;
  }, []);

  const selectManual = useCallback(() => {
    if (viewport.current === 'manual') return;
    setViewport('manual');
    if (callbacks.current.mode === 'replay') callbacks.current.onReplayFollow(false);
  }, [setViewport]);

  const applyRange = useCallback((axis: ReturnType<IChartApi['timeScale']>, range: LogicalRange) => {
    changing.current = true;
    try { axis.setVisibleLogicalRange(range); } finally { changing.current = false; }
    publishAxis(axis);
  }, [publishAxis]);

  const squeezeScope = useMemo(() => ({ viewKey, settings: squeeze }), [viewKey, squeeze]);
  const smcScope = useMemo(() => ({ viewKey, settings: smc }), [viewKey, smc]);
  const calcSmc = useMemo(() => smcScope.settings.enabled
    ? researchIndicators.superview_smc_v1.createSmc(smcScope.settings, timeframe, market, {
      exchange, confirmedGapsOnly: true, previousSameTimeframeLevels: true, configurableZoneOpacity: true,
    }) : null, [smcScope, timeframe, market, exchange]);
  const calcTrend = useMemo(() => smcScope.settings.enabled && smcScope.settings.stEnabled
    ? researchIndicators.superview_smc_v1.createTrend({
      atrPeriod: Number(smcScope.settings.stPeriod), source: String(smcScope.settings.stSource), multiplier: Number(smcScope.settings.stMultiplier),
      wilder: Boolean(smcScope.settings.stWilder), timeframe: String(smcScope.settings.stFrame), waitForClose: Boolean(smcScope.settings.stWait),
    }, timeframe, market, exchange) : null, [smcScope, timeframe, market, exchange]);
  const calcSqueeze = useMemo(() => squeezeScope.settings.enabled
    ? researchIndicators.superview_squeeze_v1.create({
      bbLength: Number(squeezeScope.settings.bbLength), bbMultiplier: Number(squeezeScope.settings.bbMultiplier), kcLength: Number(squeezeScope.settings.kcLength),
      kcMultiplier: Number(squeezeScope.settings.kcMultiplier), trueRange: Boolean(squeezeScope.settings.trueRange), compatibility: String(squeezeScope.settings.compatibility),
    }) : null, [squeezeScope]);
  const structure = useMemo(() => calcSmc?.(candles), [calcSmc, candles]);
  const trend = useMemo(() => calcTrend?.(candles) ?? [], [calcTrend, candles]);
  const momentum = useMemo(() => calcSqueeze?.(candles) ?? emptySqueeze, [calcSqueeze, candles]);
  useImperativeHandle(ref, () => ({
    fit: () => {
      const axis = chart.current?.timeScale();
      if (!axis) return;
      selectManual();
      changing.current = true;
      try { axis.fitContent(); } finally { changing.current = false; }
      publishAxis(axis);
    },
    followReplay: () => {
      const axis = chart.current?.timeScale();
      const count = sync.current?.candles.length ?? 0;
      if (!axis || !count) return;
      setViewport('follow');
      callbacks.current.onReplayFollow(true);
      changing.current = true;
      try { moveToCursor(axis, count - 1); } finally { changing.current = false; }
      publishAxis(axis);
    },
    goTo: time => {
      const scale = chart.current?.timeScale();
      const rows = sync.current?.candles;
      if (!scale || !rows?.length || time < rows[0].time || time > ((Date.parse(rows.at(-1)?.expected_close_at ?? '') || rows.at(-1)!.time * 1000) / 1000)) return false;
      const index = Math.min(lowerBound(rows, time), rows.length - 1);
      const current = scale.getVisibleLogicalRange();
      const span = current ? current.to - current.from : 90;
      selectManual();
      applyRange(scale, logicalRange(index - span / 2, index + span / 2));
      return true;
    },
    showRange: since => {
      const scale = chart.current?.timeScale();
      const rows = sync.current?.candles;
      if (!scale || !rows?.length) return;
      selectManual();
      if (since >= rows.at(-1)!.time) {
        applyRange(scale, logicalRange(Math.max(0, rows.length - 10), rows.length + 2));
        return;
      }
      const index = lowerBound(rows, since);
      applyRange(scale, logicalRange(index, rows.length + 2));
    },
  }), [applyRange, publishAxis, selectManual, setViewport]);

  useLayoutEffect(() => {
    if (!container.current) return;
    const element = container.current;
    const api = createChart(element, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: tokens.chart.background }, textColor: tokens.chart.axisText,
        fontSize: 11, attributionLogo: true, panes: { enableResize: true, separatorColor: tokens.chart.border,
          separatorHoverColor: tokens.chart.crosshair } },
      grid: { vertLines: { color: tokens.chart.grid, style: LineStyle.Dotted }, horzLines: { color: tokens.chart.grid, style: LineStyle.Dotted } },
      rightPriceScale: { borderColor: tokens.chart.border, minimumWidth: 74, scaleMargins: { top: .10, bottom: .10 } },
      timeScale: { borderColor: tokens.chart.border, rightOffset: 6, minBarSpacing: .25,
        lockVisibleTimeRangeOnResize: true, shiftVisibleRangeOnNewBar: true },
      crosshair: normalCrosshair(),
    });
    const series = api.addSeries(CandlestickSeries, {
      borderVisible: false, priceLineVisible: false, lastValueVisible: false,
    });
    const smcPrimitive = new IndicatorPrimitive();
    const trendPrimitive = new SuperTrendPrimitive();
    const priceMarker = new CurrentPriceMarker();
    series.attachPrimitive(trendPrimitive);
    series.attachPrimitive(smcPrimitive);
    series.attachPrimitive(priceMarker);
    chart.current = api;
    const unsubscribeTheme = subscribeChartTheme(api);
    displayRef.current = new ChartDisplay(api, series, palette);
    smcOverlay.current = smcPrimitive;
    trendOverlay.current = trendPrimitive;
    marker.current = priceMarker;
    drawingCallback.current?.({ chart: api, pane: api.panes()[0], priceScale: {
      coordinateToPrice: y => series.coordinateToPrice(y), priceToCoordinate: price => series.priceToCoordinate(price),
    } });
    const hover = (event: MouseEventParams) => readout.current?.hover(typeof event.time === 'number' ? event.time : undefined);
    const gesture = { x: 0, y: 0, active: false, dragged: false, suppress: false, pointers: new Set<number>() };
    const pointerDown = (event: PointerEvent) => {
      gesture.pointers.add(event.pointerId);
      if (gesture.pointers.size > 1) {
        gesture.dragged = true;
        selectManual();
        return;
      }
      gesture.x = event.clientX;
      gesture.y = event.clientY;
      gesture.active = true;
      gesture.dragged = false;
      gesture.suppress = false;
    };
    const pointerMove = (event: PointerEvent) => {
      if (!gesture.active || !gesture.pointers.has(event.pointerId)) return;
      if (gesture.pointers.size > 1) { gesture.dragged = true; selectManual(); return; }
      if (Math.hypot(event.clientX - gesture.x, event.clientY - gesture.y) > 4) {
        gesture.dragged = true;
        selectManual();
      }
    };
    const pointerUp = (event: PointerEvent) => {
      if (!gesture.pointers.delete(event.pointerId)) return;
      if (gesture.pointers.size) return;
      gesture.active = false;
      gesture.suppress = gesture.dragged;
    };
    const pointerCancel = (event: PointerEvent) => {
      if (!gesture.pointers.delete(event.pointerId)) return;
      if (gesture.pointers.size) return;
      gesture.active = false;
      gesture.suppress = gesture.dragged;
    };
    const wheel = () => selectManual();
    const click = (event: MouseEventParams) => {
      if (!callbacks.current.selecting) return;
      if (gesture.suppress) { gesture.suppress = false; return; }
      if (event.paneIndex !== 0) return;
      const size = api.paneSize(0);
      const point = event.point;
      if (!point || point.x < 0 || point.x > size.width || point.y < 0 || point.y > size.height) return;
      if (event.time === undefined) return;
      const time = chartTime(event.time);
      if (time === null) return;
      callbacks.current.onSelectStart(time);
    };
    let timer = 0;
    const save = (range: LogicalRange | null) => {
      if (!range) return;
      publishAxis(api.timeScale());
      if (changing.current || !sync.current?.candles.length) return;
      // Replay navigation is intentionally ephemeral: only live viewports persist.
      if (callbacks.current.mode === 'replay') return;
      const key = sync.current.key;
      const candles = sync.current.candles;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        if (callbacks.current.mode !== 'live' || callbacks.current.viewKey !== key) return;
        saveViewport(key, range, candles);
        if (range.from < 22) callbacks.current.onOlder();
      }, 140);
    };
    const rememberPane = () => {
      const pane = squeezeSeries.current?.pane;
      if (pane) {
        const height = pane.getHeight() / Math.max(1, element.clientHeight);
        const previous = readSuperView().paneHeight ?? .2;
        if (Math.abs(previous - height) > .01) saveSuperView({ paneHeight: height });
      }
    };
    api.subscribeCrosshairMove(hover);
    api.subscribeClick(click);
    api.timeScale().subscribeVisibleLogicalRangeChange(save);
    element.dataset.viewport = viewport.current;
    element.addEventListener('pointerdown', pointerDown);
    element.addEventListener('wheel', wheel, { passive: true });
    element.addEventListener('dblclick', selectManual);
    window.addEventListener('pointermove', pointerMove);
    window.addEventListener('pointerup', pointerUp);
    window.addEventListener('pointercancel', pointerCancel);
    element.addEventListener('pointerup', rememberPane);
    return () => {
      window.clearTimeout(timer);
      api.unsubscribeCrosshairMove(hover);
      api.unsubscribeClick(click);
      api.timeScale().unsubscribeVisibleLogicalRangeChange(save);
      element.removeEventListener('pointerdown', pointerDown);
      element.removeEventListener('wheel', wheel);
      element.removeEventListener('dblclick', selectManual);
      window.removeEventListener('pointermove', pointerMove);
      window.removeEventListener('pointerup', pointerUp);
      window.removeEventListener('pointercancel', pointerCancel);
      element.removeEventListener('pointerup', rememberPane);
      drawingCallback.current?.(null);
      series.detachPrimitive(priceMarker);
      unsubscribeTheme();
      api.remove();
      chart.current = null;
      displayRef.current = null;
      squeezeSeries.current = null;
      sync.current = null;
      squeezed.current = null;
    };
  }, [publishAxis, selectManual]);

  useLayoutEffect(() => {
    // Replay viewports are owned by the explicit FOLLOW/MANUAL controller: an
    // appended candle must never drag the chart along by itself.
    chart.current?.timeScale().applyOptions({ shiftVisibleRangeOnNewBar: source.mode !== 'replay' });
  }, [source.mode]);
  useLayoutEffect(() => {
    chart.current?.applyOptions({ crosshair: selecting ? selectionCrosshair() : normalCrosshair() });
  }, [selecting]);

  useLayoutEffect(() => {
    let formatter: Intl.DateTimeFormat;
    try {
      formatter = new Intl.DateTimeFormat(undefined, { timeZone: timezone, month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
    } catch {
      formatter = new Intl.DateTimeFormat(undefined, { timeZone: 'UTC', dateStyle: 'short', timeStyle: 'short' });
    }
    chart.current?.applyOptions({
      grid: { vertLines: { visible: grid }, horzLines: { visible: grid } },
      timeScale: { timeVisible: isIntradayInterval(timeframe), secondsVisible: false,
        tickMarkFormatter: (time: Time, type: TickMarkType) => typeof time === 'number' && type >= 3
          ? formatter.formatToParts(time * 1000).filter(part => ['hour', 'minute'].includes(part.type)).map(part => part.value).join(':') : null },
      localization: { timeFormatter: (time: Time) => typeof time === 'number' ? formatter.format(time * 1000) : String(time) },
    });
  }, [grid, timeframe, timezone]);

  useLayoutEffect(() => {
    displayRef.current?.setFormat({ type: 'price', precision: digits, minMove: minMoveFromMetadata(metadata) ?? Number('1e-' + digits) });
  }, [digits, metadata]);

  useLayoutEffect(() => {
    const axis = chart.current?.timeScale();
    if (!axis) return;
    changing.current = true;
    try { displayRef.current?.setType(chartType, sync.current); } finally { changing.current = false; }
    publishAxis(axis);
  }, [chartType, publishAxis]);

  useLayoutEffect(() => {
    const api = chart.current;
    if (!api) return;
    if (!squeeze.enabled && squeezeSeries.current) {
      api.removePane(squeezeSeries.current.pane.paneIndex());
      squeezeSeries.current = null;
      squeezed.current = null;
    }
    if (squeeze.enabled && !squeezeSeries.current) {
      const paneIndex = api.panes().length;
      const histogram = api.addSeries(HistogramSeries, { lastValueVisible: true, priceLineVisible: false, base: 0,
        priceFormat: studyValueFormat }, paneIndex);
      const markers = new SqueezeMarkers();
      histogram.attachPrimitive(markers);
      histogram.priceScale().applyOptions({ scaleMargins: { top: .15, bottom: .15 } });
      const pane = api.panes()[paneIndex];
      const ratio = Math.max(.12, Math.min(.58, readSuperView().paneHeight ?? .2));
      pane?.setStretchFactor(ratio / (1 - ratio));
      squeezeSeries.current = { histogram, markers, pane };
    }
  }, [squeeze.enabled]);

  useLayoutEffect(() => {
    const api = chart.current;
    const display = displayRef.current;
    if (!display || !api) return;
    const previous = sync.current;
    const axis = api.timeScale();
    const range = axis.getVisibleLogicalRange();
    const inSession = source.mode === 'replay' && !selecting;
    const sessionStart = inSession && !wasSession.current;
    wasSession.current = inSession;
    if (sessionStart) callbacks.current.onReplayFollow(viewport.current === 'follow');
    changing.current = true;
    try {
      const updated = syncChartSeries({ key: viewKey, candles, previous, candleSeries: display.candles,
        volumeSeries: display.volumeSeries, colors: palette, trendColors: structure?.colors });
      sync.current = updated;
      const newest = candles.length - 1;
      if (newest < 0) return;
      if (initialized.current !== contextKey) {
        initialized.current = contextKey;
        const stored = source.mode === 'live' ? storedViewport(contextKey, candles) : null;
        const bars = Math.min(160, Math.floor((container.current?.clientWidth ?? 800) / 7));
        const next = stored ?? logicalRange(Math.max(0, newest - bars), newest + 6);
        axis.setVisibleLogicalRange(next);
        publishAxis(axis);
        api.priceScale('right', 0).applyOptions({ autoScale: true });
        return;
      }
      if (!range || !previous?.candles.length || updated === previous) {
        if (inSession && viewport.current === 'follow' && previous && !previous.candles.length) {
          moveToCursor(axis, newest, range ?? undefined);
        }
        publishAxis(axis);
        return;
      }
      const cursorChanged = previous.candles.at(-1)?.time !== candles.at(-1)?.time;
      if (inSession && viewport.current === 'follow' && (cursorChanged || sessionStart)) {
        moveToCursor(axis, newest, range);
      } else if (updated.mutation === 'replace' || candles.length < previous.candles.length) {
        const rebased = rebaseRange(range, previous.candles, candles);
        axis.setVisibleLogicalRange(inSession && !sessionStart ? rebased : clampRange(rebased, newest));
      } else if (inSession && viewport.current === 'manual' && cursorChanged) {
        axis.setVisibleLogicalRange(range);
      }
      publishAxis(axis);
    } finally {
      changing.current = false;
    }
  }, [candles, structure, viewKey, contextKey, source.mode, selecting, publishAxis]);

  useLayoutEffect(() => {
    smcOverlay.current?.set(candles, [], structure?.drawings ?? [], {});
    trendOverlay.current?.set(trend, smc);
    marker.current?.set({ ...source, candle: latest, color: latest ? structure?.colors.get(latest.time) : undefined });
  }, [candles, latest, smc, source, structure, trend]);

  useLayoutEffect(() => {
    const pane = squeezeSeries.current;
    if (!pane) return;
    const previous = squeezed.current;
    const toData = (row: SqueezePoint) => row.momentum === null
      ? { time: row.time as UTCTimestamp }
      : { time: row.time as UTCTimestamp, value: row.momentum, color: String(squeeze[row.momentumState!]) };
    const tail = momentum.at(-1);
    const older = previous?.settings === squeeze && previous.key === viewKey ? previous.points : emptySqueeze;
    const difference = momentum.length - older.length;
    if (older.length && difference < 0 && momentum.every((point, index) => point === older[index])
      && older.slice(momentum.length).every(point => point.momentum !== null)) {
      pane.histogram.pop(-difference);
    } else if (older.length && tail && (difference === 0 || difference === 1)
      && older.every((point, index) => (difference === 0 && index === older.length - 1) || point === momentum[index])) {
      if (tail !== older.at(-1)) pane.histogram.update(toData(tail));
    } else {
      pane.histogram.setData(momentum.map(toData));
    }
    pane.markers.set(momentum, squeeze);
    squeezed.current = { key: viewKey, points: momentum, settings: squeeze };
  }, [momentum, squeeze, viewKey]);

  useOptionalIndicatorSeries(chart, candles, viewKey, timeframe, market, exchange, indicatorOptions);

  const invalidTrend = calcTrend && !supportsGapTimeframe(String(smc.stFrame), timeframe, market, exchange);
  const liveStatus = legendStatus(source);
  const invalidFvg = calcSmc && smc.gaps && !supportsGapTimeframe(String(smc.timeframe), timeframe, market, exchange);
  const lastTrend = trend.at(-1);
  return <div className="research-chart" data-selecting={selecting || undefined}
    data-crosshair={selecting ? 'selection' : 'default'} data-chart-type={chartType}>
    <div className="research-readout tv-legend">
      <div className="tv-legend-line tv-legend-title">
        {symbol && <span className="tv-legend-badge" aria-hidden="true" style={{ background: legendBadgeColor(symbol) }}>{symbol.trim().slice(0, 1).toUpperCase()}</span>}
        {instrument && <span className="research-context">{title ?? instrument}</span>}
        {title && <span className="tv-legend-meta">· {tvInterval(timeframe)}</span>}
        {exchange && <span className="tv-legend-meta">· {exchange}</span>}
        {latest && <span className={'tv-legend-status ' + liveStatus.tone} title={liveStatus.title}>
          <span className="tv-legend-dot" aria-hidden="true" />{liveStatus.label}</span>}
      </div>
      <div className="tv-legend-line">
      <PriceReadout key={viewKey} ref={readout} candles={candles} digits={digits} />
      </div>
      <div className="tv-legend-line tv-legend-notes">
      {invalidTrend && <span>SuperTrend timeframe unavailable</span>}
      {invalidFvg && <span>FVG timeframe unavailable</span>}
      {latest && calcTrend && !invalidTrend && lastTrend?.atr == null && <span>SuperTrend warming up</span>}
      {lastTrend?.provisional && <span>SuperTrend provisional</span>}
      {latest && squeeze.enabled && momentum.at(-1)?.momentum == null && <span>Squeeze warming up</span>}
      {indicatorOptions?.comparisonStatus && <span>{indicatorOptions.comparisonStatus}</span>}
      </div>
    </div>
    <div ref={container} className="research-canvas" aria-label="SuperView price and indicator chart" />
  </div>;
}

function logicalRange(from: number, to: number) {
  return { from: from as Logical, to: to as Logical };
}

/**
 * Keeps the visible time window stable when the underlying array is replaced.
 * Anchoring on the left edge (not the first bar) also handles prepended history.
 */
function rebaseRange(
  range: LogicalRange,
  previous: readonly ReconciledCandle[],
  candles: readonly ReconciledCandle[],
): LogicalRange {
  const index = Math.max(0, Math.min(previous.length - 1, Math.round(range.from)));
  const anchor = previous[index]?.time;
  const nextIndex = anchor === undefined ? -1 : exactTimeIndex(candles, anchor);
  if (nextIndex < 0) return range;
  const offset = nextIndex - index;
  return offset === 0 ? range : { from: range.from + offset, to: range.to + offset };
}

/** Moves a viewport only when it no longer contains any candle. */
function clampRange(range: LogicalRange, newest: number): LogicalRange {
  const span = Math.max(1, range.to - range.from);
  if (range.to <= 0) return { from: 0, to: span };
  if (range.from > newest) return { from: newest + 1 - span, to: newest + 1 };
  return range;
}

function chartTime(time: Time | null | undefined): number | null {
  if (typeof time === 'number') return Number.isFinite(time) ? time : null;
  if (typeof time === 'string') return parseTimestampToEpochSeconds(time.length === 10 ? time + 'T00:00:00Z' : time);
  return time ? Date.UTC(time.year, time.month - 1, time.day) / 1000 : null;
}

function moveToCursor(axis: ReturnType<IChartApi['timeScale']>, index: number, previous = axis.getVisibleLogicalRange()) {
  const span = previous ? previous.to - previous.from : 90;
  axis.setVisibleLogicalRange(logicalRange(index + 6 - span, index + 6));
}

interface ReadoutHandle {
  hover: (time?: number) => void;
}

/** TradingView-style legend status: "Live", "Indicative data", "Market closed" or "Replay". */
export function legendStatus(source: ResearchSource): { label: string; title: string; tone: string } {
  if (source.mode === 'replay') return { label: 'Replay', title: 'Historical replay data', tone: 'tv-muted' };
  if (source.marketStatus === 'closed') return { label: 'Market closed', title: 'The market is closed; showing the last completed session.', tone: 'tv-muted' };
  if (source.forming) return { label: 'Live', title: 'The newest bar is forming from live quotes.', tone: 'tv-live' };
  return { label: 'Indicative data', title: 'Only completed bars are shown; the forming bar has not arrived yet.', tone: '' };
}

/** Stable, theme-independent badge colour for the legend icon (TradingView shows the coin/exchange logo). */
export function legendBadgeColor(symbol: string): string {
  let hash = 0;
  for (const char of symbol.trim().toUpperCase()) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  const palette = ['#F7931A', '#627EEA', '#26A17B', '#9945FF', '#F3BA2F', '#2775CA', '#E84142', '#2962FF', '#089981', '#7E57C2'];
  return palette[hash % palette.length];
}

// Crosshair changes only affect these four values. Search the ordered bars
// without allocating a new history-sized index on each quote or replay step.
function PriceReadout({ ref, candles, digits }: {
  ref: Ref<ReadoutHandle>; candles: ReconciledCandle[]; digits: number;
}) {
  const [hovered, setHovered] = useState<number>();
  useImperativeHandle(ref, () => ({ hover: setHovered }), []);
  const index = hovered === undefined ? -1 : exactTimeIndex(candles, hovered);
  const display = candles[index] ?? candles.at(-1);
  if (!display) return null;
  const at = candles.indexOf(display);
  const previous = at > 0 ? candles[at - 1] : undefined;
  const change = previous ? display.close - previous.close : undefined;
  const tone = change === undefined ? '' : change < 0 ? 'tv-down' : 'tv-up';
  const sign = change !== undefined && change > 0 ? '+' : '';
  const percent = change !== undefined && previous!.close !== 0 ? change / previous!.close * 100 : undefined;
  return <span className="num tv-ohlc">
    <span><span className="tv-ohlc-label">O</span>{formatNumber(display.open, digits)}</span>
    <span><span className="tv-ohlc-label">H</span>{formatNumber(display.high, digits)}</span>
    <span><span className="tv-ohlc-label">L</span>{formatNumber(display.low, digits)}</span>
    <span className={tone}><span className="tv-ohlc-label">C</span>{formatNumber(display.close, digits)}</span>
    {change !== undefined && <span className={tone}>{sign}{formatNumber(change, digits)} ({sign}{formatNumber(percent ?? 0, 2)}%)</span>}
  </span>;
}
