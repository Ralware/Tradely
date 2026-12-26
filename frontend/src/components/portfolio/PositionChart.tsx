import { tokens, useThemeMode } from '../../styles/theme';
import { useEffect, useMemo, useRef } from 'react';
import {
  CandlestickSeries,
  CrosshairMode,
  LineStyle,
  createChart,
  createSeriesMarkers,
  type IPriceLine,
  type SeriesMarker,
  type Time,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
} from 'lightweight-charts';
import { chartThemeOptions, subscribeChartTheme } from '../charts/chartTheme';
import { directionLabel, positionActivity } from '../../utils/positionTerminology';
import type { Candle, Transaction } from '../../types/api';
import { parseTimestampToEpochSeconds } from '../charts/liveCandleUtils';
import { EmptyState } from '../common/States';
import { pricePrecisionFor } from '../../utils/precision';

export function PositionChart({
  candles, transactions, marketPrice, height = 300, eventMarkers, historical = false,
  intraday = false, pricePrecision, ariaLabel = 'Price Chart',
}: {
  candles: Candle[];
  transactions: Transaction[];
  marketPrice: number | null;
  height?: number;
  eventMarkers?: SeriesMarker<Time>[];
  historical?: boolean;
  intraday?: boolean;
  pricePrecision?: number;
  ariaLabel?: string;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const markersRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const priceLine = useRef<IPriceLine | null>(null);
  const fitted = useRef(false);
  const hasCandles = candles.length !== 0;
  const themeMode = useThemeMode();
  // Provider precision can be very fine for crypto execution values. Use a
  // magnitude-aware presentation precision for the chart axis so large prices
  // do not render labels such as 120000.00000000; stored candle values remain
  // untouched and transaction calculations keep their provider precision.
  const visualPrecision = pricePrecision == null ? null : pricePrecision > 4
    ? Math.min(pricePrecision, pricePrecisionFor(candles.at(-1)?.close, null))
    : pricePrecision;

  useEffect(() => {
    const element = containerRef.current;
    if (!element || !hasCandles) return;

    const themed = chartThemeOptions('panel');
    const chart: IChartApi = createChart(element, {
      autoSize: true,
      layout: {
        ...themed.layout,
        fontSize: 11,
        fontFamily: '-apple-system, BlinkMacSystemFont, "Trebuchet MS", Roboto, Ubuntu, sans-serif',
        attributionLogo: false,
      },
      grid: themed.grid,
      rightPriceScale: { borderColor: tokens.chart.border, scaleMargins: { top: 0.1, bottom: 0.1 } },
      timeScale: { borderColor: tokens.chart.border, timeVisible: intraday, secondsVisible: false, rightOffset: 4 },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: tokens.chart.crosshair, width: 1, style: LineStyle.Dashed, labelBackgroundColor: tokens.chart.tooltip },
        horzLine: { color: tokens.chart.crosshair, width: 1, style: LineStyle.Dashed, labelBackgroundColor: tokens.chart.tooltip },
      },
    });
    const unsubscribeTheme = subscribeChartTheme(chart, 'panel');

    const series: ISeriesApi<'Candlestick'> = chart.addSeries(CandlestickSeries, {
      upColor: tokens.chart.positionCandleUp, downColor: tokens.chart.positionCandleDown, borderVisible: true,
      borderUpColor: tokens.chart.positionCandleUp, borderDownColor: tokens.chart.candleDownBorder,
      wickUpColor: tokens.chart.positionCandleUp, wickDownColor: tokens.chart.candleDownBorder, priceLineVisible: false,
      ...(visualPrecision == null ? {} : { priceFormat: {
        type: 'price' as const, precision: visualPrecision, minMove: 10 ** -visualPrecision,
      } }),
    });
    chartRef.current = chart;
    seriesRef.current = series;
    markersRef.current = createSeriesMarkers(series, []);
    return () => {
      priceLine.current = null;
      seriesRef.current = null;
      chartRef.current = null;
      markersRef.current = null;
      fitted.current = false;
      unsubscribeTheme();
      chart.remove();
    };
  }, [hasCandles, intraday, visualPrecision]);

  const data = useMemo(() => candles.flatMap((candle) => {
      const seconds = parseTimestampToEpochSeconds(candle.timestamp);
      if (seconds === null) return [];
      const color = candle.close > candle.open ? tokens.chart.positionCandleUp : candle.close < candle.open ? tokens.chart.positionCandleDown : tokens.chart.candleNeutral;
      const stroke = candle.close < candle.open ? tokens.chart.candleDownBorder : color;
      return [{
        time: seconds as Time,
        open: candle.open, high: candle.high, low: candle.low, close: candle.close,
        color, borderColor: stroke, wickColor: stroke,
      }];
  }), [candles, themeMode]);

  useEffect(() => {
    const series = seriesRef.current;
    const scale = chartRef.current?.timeScale();
    if (!series || !scale) return;
    const range = fitted.current && !historical ? scale.getVisibleRange() : null;
    series.setData(data);
    if (range) scale.setVisibleRange(range);
    else if (data.length) scale.fitContent();
    fitted.current = data.length > 0;
  }, [data, historical, intraday, visualPrecision]);  // data depends on themeMode

  useEffect(() => {
    if (eventMarkers) {
      markersRef.current?.setMarkers(eventMarkers);
      return;
    }
    const days = new Map(data.map(candle => [new Date(Number(candle.time) * 1000).toISOString().slice(0, 10), candle.time as Time]));
    const markers = transactions.flatMap((transaction): SeriesMarker<Time>[] => {
      const timestamp = parseTimestampToEpochSeconds(transaction.trade_time);
      if (timestamp === null) return [];
      const time = days.get(new Date(timestamp * 1000).toISOString().slice(0, 10));
      if (time === undefined) return [];
      const { direction, action, close } = positionActivity(transaction);
      return [{
        time, position: close ? 'aboveBar' : 'belowBar',
        shape: close ? 'circle' : direction === 'LONG' ? 'arrowUp' : 'arrowDown',
        text: `${action} ${directionLabel(direction)}`,
        color: direction === 'LONG' ? tokens.colors.green : tokens.colors.red,
      }];
    });
    markersRef.current?.setMarkers(markers.sort((left, right) => Number(left.time) - Number(right.time)));
  }, [data, transactions, eventMarkers, intraday, pricePrecision]);

  useEffect(() => {
    const series = seriesRef.current;
    if (!series) return;
    if (marketPrice === null) {
      if (priceLine.current) series.removePriceLine(priceLine.current);
      priceLine.current = null;
    } else if (priceLine.current) {
      priceLine.current.applyOptions({ price: marketPrice });
    } else {
      priceLine.current = series.createPriceLine({ price: marketPrice, title: 'Market Price', lineStyle: LineStyle.Dashed });
    }
  }, [marketPrice, hasCandles]);

  if (!hasCandles) {
    return <EmptyState title="No Price History" description="Candles are unavailable for this instrument." icon="chart" />;
  }
  return <div ref={containerRef} style={{ height }} className="workstation-chart-surface w-full" aria-label={ariaLabel} />;
}
