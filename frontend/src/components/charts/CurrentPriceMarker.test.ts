import { tokens } from '../../styles/theme';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { SeriesAttachedParameter } from 'lightweight-charts';
import { CurrentPriceMarker, candlePalette } from './CurrentPriceMarker';
import { countdownClose, formatRemaining, remainingAt } from './CandleCountdown';
import { candlePoint } from './chartSeriesSync';
import type { ReconciledCandle } from './candleReconcile';

const opened = Date.UTC(2025, 10, 28, 14, 30);
const end = opened + 1200_000;
const bar: ReconciledCandle = { time: opened / 1000, timestamp: new Date(opened).toISOString(),
  expected_close_at: new Date(end).toISOString(), open: 10, close: 11, high: 12, low: 8, volume: null, status: 'forming' };

afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe('native current-price marker', () => {
  it('updates the same native line for completed, bullish, bearish, neutral and styled candles', () => {
    vi.stubGlobal('document', new EventTarget());
    vi.stubGlobal('window', globalThis);
    const applyOptions = vi.fn();
    const series = { createPriceLine: vi.fn(() => ({ applyOptions })), removePriceLine: vi.fn() };
    const marker = new CurrentPriceMarker();
    marker.attached({ series, requestUpdate: vi.fn() } as unknown as SeriesAttachedParameter);
    marker.set({ mode: 'replay', candle: bar });
    expect(series.createPriceLine).toHaveBeenCalledWith(expect.objectContaining({ price: 11, color: candlePalette.up, axisLabelColor: tokens.colors.accent }));
    for (const close of [9, 10, 11, 11.12345678]) {
      const candle = { ...bar, close };
      marker.set({ mode: 'replay', candle });
      const point = candlePoint(candle, { ...candlePalette, volumeUp: '', volumeDown: '', volumeNeutral: '' });
      expect(applyOptions).toHaveBeenLastCalledWith(expect.objectContaining({ price: close, color: point.color, axisLabelColor: tokens.colors.accent }));
    }
    marker.set({ mode: 'replay', candle: { ...bar, close: 9 }, color: '#123456ff' });
    expect(applyOptions).toHaveBeenLastCalledWith(expect.objectContaining({ color: '#123456', axisLabelTextColor: '#ffffff' }));
    marker.set({ mode: 'replay', candle: null });
    expect(series.removePriceLine).toHaveBeenCalledTimes(1);
    expect(series.createPriceLine).toHaveBeenCalledTimes(1);
    marker.detached();
  });

  it('uses authoritative closes, synchronized clocks and non-negative fixed-width formatting', () => {
    expect(countdownClose(bar, 'open')).toBe(end);
    expect(countdownClose(bar, 'closed')).toBeNull();
    expect(countdownClose({ ...bar, expected_close_at: bar.timestamp })).toBeNull();
    expect(countdownClose({ ...bar, expected_close_at: 'corrupt' })).toBeNull();
    expect(formatRemaining(remainingAt(end, end - 12_000, 5_000))).toBe('00:07');
    expect(formatRemaining(-1)).toBe('00:00');
    expect(formatRemaining(3_608_000)).toBe('01:00:08');
    expect(formatRemaining(2 * 86_400_000 + 3_608_000)).toBe('2d 01:00:08');
  });

  it('invalidates the canvas on time ticks without recreating the line and stops for replay, closure and unmount', () => {
    vi.useFakeTimers({ now: end - 3500 });
    vi.stubGlobal('document', new EventTarget());
    vi.stubGlobal('window', globalThis);
    const series = { createPriceLine: vi.fn(() => ({ applyOptions: vi.fn() })), removePriceLine: vi.fn() };
    const invalidate = vi.fn();
    const marker = new CurrentPriceMarker();
    marker.attached({ series, requestUpdate: invalidate } as unknown as SeriesAttachedParameter);
    marker.set({ mode: 'live', candle: bar, forming: bar, clockOffset: 500, marketStatus: 'open' });
    expect(vi.getTimerCount()).toBe(1);
    vi.advanceTimersByTime(1500);
    expect(invalidate).toHaveBeenCalledTimes(2);
    expect(series.createPriceLine).toHaveBeenCalledTimes(1);
    marker.set({ mode: 'replay', candle: { ...bar, status: 'final' } });
    expect(vi.getTimerCount()).toBe(0);
    marker.set({ mode: 'live', candle: bar, forming: bar, marketStatus: 'closed' });
    expect(vi.getTimerCount()).toBe(0);
    marker.set({ mode: 'live', candle: bar, forming: bar, marketStatus: 'open' });
    expect(vi.getTimerCount()).toBe(0);
    marker.set({ mode: 'live', candle: bar, forming: bar, clockOffset: 0, marketStatus: 'open' });
    expect(vi.getTimerCount()).toBe(1);
    marker.detached();
    expect(vi.getTimerCount()).toBe(0);
  });
});
