import tokens from '../../styles/tokens.json';
import { useEffect, useRef } from 'react';
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  LineStyle,
  createChart,
  createSeriesMarkers,
  type IPriceLine,
  type SeriesMarker,
  type Time,
  type IChartApi,
  type ISeriesApi,
} from 'lightweight-charts';
import { directionLabel, positionActivity } from '../../utils/positionTerminology';
import type { Candle, Transaction } from '../../types/api';
import { parseTimestampToEpochSeconds } from '../charts/liveCandleUtils';
import { EmptyState } from '../common/States';

export function PositionChart({ candles, transactions, marketPrice, height = 300 }: { candles: Candle[]; transactions: Transaction[]; marketPrice: number | null; height?: number }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const seriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const priceLine = useRef<IPriceLine | null>(null);

  useEffect(() => {
    const element = containerRef.current;
    if (!element || candles.length === 0) return;

    const chart: IChartApi = createChart(element, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: tokens.colors.bg },
        textColor: tokens.colors.muted,
        fontSize: 11,
        fontFamily: 'Inter, ui-sans-serif, system-ui, sans-serif',
        attributionLogo: false,
      },
      grid: { vertLines: { color: tokens.chart.grid }, horzLines: { color: tokens.chart.grid } },
      rightPriceScale: { borderColor: tokens.colors.border, scaleMargins: { top: 0.1, bottom: 0.1 } },
      timeScale: { borderColor: tokens.colors.border, timeVisible: false, secondsVisible: false, rightOffset: 4 },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: tokens.chart.crosshair, width: 1, style: LineStyle.Dashed, labelBackgroundColor: tokens.colors.panel },
        horzLine: { color: tokens.chart.crosshair, width: 1, style: LineStyle.Dashed, labelBackgroundColor: tokens.colors.panel },
      },
    });

    const series: ISeriesApi<'Candlestick'> = chart.addSeries(CandlestickSeries, {
      upColor: '#268bff', downColor: '#f2f2f2', borderVisible: false,
      wickUpColor: '#268bff', wickDownColor: '#f2f2f2', priceLineVisible: false,
    });
    const data = candles.flatMap((candle) => {
      const seconds = parseTimestampToEpochSeconds(candle.timestamp);
      if (seconds === null) return [];
      const color = candle.close > candle.open ? '#268bff' : candle.close < candle.open ? '#f2f2f2' : '#929292';
      return [{
        time: seconds as never,
        open: candle.open, high: candle.high, low: candle.low, close: candle.close,
        color, borderColor: color, wickColor: color,
      }];
    });
    seriesRef.current = series;
    series.setData(data);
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
        color: direction === 'LONG' ? '#22c55e' : '#ef4444',
      }];
    });
    createSeriesMarkers(series, markers.sort((left, right) => Number(left.time) - Number(right.time)));
    chart.timeScale().fitContent();
    return () => {
      priceLine.current = null;
      seriesRef.current = null;
      chart.remove();
    };
  }, [candles, transactions]);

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
  }, [marketPrice, candles, transactions]);

  if (candles.length === 0) {
    return <EmptyState title="No Price History" description="Candles are unavailable for this instrument." icon="chart" />;
  }
  return <div ref={containerRef} style={{ height }} className="w-full" aria-label="Price Chart" />;
}
