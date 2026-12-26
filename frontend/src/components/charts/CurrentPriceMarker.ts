import {
  LineStyle, type IPriceLine, type ISeriesApi, type ISeriesPrimitive,
  type IPrimitivePaneView, type SeriesAttachedParameter,
} from 'lightweight-charts';
import type { Candle } from '../../types/api';
import { tokens } from '../../styles/theme';
import { dynamicPointColors } from './chartTheme';
import { countdownClose, formatRemaining, remainingAt } from './CandleCountdown';
import type { ReconciledCandle } from './candleReconcile';
import { candleColor } from './chartSeriesSync';

/** Candle/volume colors that read the active theme on each access (spreadable). */
export const candlePalette = dynamicPointColors();

export type CurrentPrice = {
  candle: ReconciledCandle | null;
  color?: string;
} & ({ mode: 'replay' } | { mode: 'live'; forming?: Candle | null; clockOffset?: number; marketStatus?: string });

export function markerForeground(color: string): string {
  const rgb = color.slice(1, 7).match(/.{2}/g)?.map(value => {
    const channel = Number.parseInt(value, 16) / 255;
    return channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4;
  });
  return rgb && .2126 * rgb[0] + .7152 * rgb[1] + .0722 * rgb[2] > .179 ? '#000000' : '#ffffff';
}

export class CurrentPriceMarker implements ISeriesPrimitive {
  private series?: ISeriesApi<'Candlestick'>;
  private invalidate?: () => void;
  private line?: IPriceLine;
  private state?: { price: number; color: string; foreground: string };
  private close: number | null = null;
  private clockOffset?: number;
  private timer?: number;
  private text = '';

  // The library's native axis labels accept one line. Paint the countdown
  // beside that label in the price pane at the same price coordinate.
  private readonly panes: readonly IPrimitivePaneView[] = [{
    zOrder: () => 'top',
    renderer: () => ({
      draw: target => {
        const state = this.state;
        if (!state || !this.text) return;
        const y = this.series?.priceToCoordinate(state.price);
        if (y == null) return;
        target.useMediaCoordinateSpace(({ context, mediaSize }) => {
          const height = 16;
          if (y < 0 || y > mediaSize.height || mediaSize.height < height) return;
          const center = Math.max(height / 2, Math.min(y, mediaSize.height - height / 2));
          context.save();
          context.font = '11px monospace';
          const width = context.measureText(this.text).width + 10;
          // TradingView shows the candle countdown in a neutral box, not in the candle color.
          context.fillStyle = tokens.colors.surface2;
          context.fillRect(mediaSize.width - width, center - height / 2, width, height);
          context.fillStyle = tokens.colors.text;
          context.textBaseline = 'middle';
          context.textAlign = 'right';
          context.fillText(this.text, mediaSize.width - 5, center);
          context.restore();
        });
      },
    }),
  }];

  paneViews() { return this.panes; }

  attached({ series, requestUpdate }: SeriesAttachedParameter): void {
    this.series = series as ISeriesApi<'Candlestick'>;
    this.invalidate = requestUpdate;
    document.addEventListener('visibilitychange', this.syncTimer);
  }

  detached(): void {
    document.removeEventListener('visibilitychange', this.syncTimer);
    window.clearTimeout(this.timer);
    this.timer = undefined;
    this.series = undefined;
    this.invalidate = undefined;
    this.line = undefined;
  }

  set(value: CurrentPrice): void {
    const { candle } = value;
    const previous = this.state;
    const previousClose = this.close;
    const previousOffset = this.clockOffset;
    if (!this.series) return;
    if (!candle || !Number.isFinite(candle.close)) {
      if (this.line) this.series.removePriceLine(this.line);
      this.line = undefined;
      this.state = undefined;
    } else {
      const price = candle.close;
      const color = (value.color ?? candleColor(candle, candlePalette)).slice(0, 7);
      const foreground = markerForeground(color);
      this.state = { price, color, foreground };
      if (price !== previous?.price || color !== previous.color || !this.line) {
        // TradingView paints the last-price scale label in the accent blue regardless of candle direction.
        const style = { price, color, axisLabelColor: tokens.colors.accent, axisLabelTextColor: markerForeground(tokens.colors.accent) };
        if (this.line) this.line.applyOptions(style);
        else this.line = this.series.createPriceLine({ ...style, lineWidth: 1, lineStyle: LineStyle.Dotted, title: '' });
      }
    }
    this.close = value.mode === 'live' && Number.isFinite(value.clockOffset)
      && candle?.status === 'forming' && value.forming?.timestamp === candle.timestamp
      ? countdownClose(value.forming, value.marketStatus) : null;
    this.clockOffset = value.mode === 'live' ? value.clockOffset : undefined;
    if (this.close !== previousClose || this.clockOffset !== previousOffset) this.syncTimer();
  }

  private syncTimer = () => {
    window.clearTimeout(this.timer);
    this.timer = undefined;
    const remaining = this.close === null ? null : remainingAt(this.close, Date.now(), this.clockOffset);
    const next = remaining === null || remaining <= 0 ? '' : formatRemaining(remaining);
    if (next !== this.text) {
      this.text = next;
      this.invalidate?.();
    }
    if (remaining !== null && remaining > 0 && !document.hidden) {
      this.timer = window.setTimeout(this.syncTimer, (remaining % 1000 || 1000) + 12);
    }
  };
}
