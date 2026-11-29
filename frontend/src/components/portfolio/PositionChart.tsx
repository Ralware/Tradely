import tokens from '../../styles/tokens.json';
import { useEffect, useRef } from 'react';
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  LineStyle,
  createChart,
  type IChartApi,
  type ISeriesApi,
} from 'lightweight-charts';
import type { Candle } from '../../types/api';
import { parseTimestampToEpochSeconds } from '../charts/liveCandleUtils';
import { EmptyState } from '../common/States';

export function PositionChart({ candles, height = 300 }: { candles: Candle[]; height?: number }) {
  const containerRef = useRef<HTMLDivElement | null>(null);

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
    series.setData(data);
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [candles]);

  if (candles.length === 0) {
    return <EmptyState title="No Price History" description="Candles are unavailable for this instrument." icon="chart" />;
  }
  return <div ref={containerRef} style={{ height }} className="w-full" aria-label="Price Chart" />;
}
