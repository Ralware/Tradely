import type {
  IPrimitivePaneRenderer, IPrimitivePaneView, ISeriesApi, ISeriesPrimitive, SeriesAttachedParameter, UTCTimestamp,
} from 'lightweight-charts';
import tokens from '../styles/tokens.json';
import type { Settings } from './preferences';
import type { SqueezePoint } from './squeezeMomentum';
import type { SuperTrendPoint } from './supertrend';

type CanvasTarget = Parameters<IPrimitivePaneRenderer['draw']>[0];

abstract class SeriesCanvas implements ISeriesPrimitive {
  protected attachedTo?: SeriesAttachedParameter;
  private readonly views: readonly IPrimitivePaneView[] = [{
    renderer: () => ({ draw: target => this.draw(target) }),
  }];
  attached(params: SeriesAttachedParameter) { this.attachedTo = params; }
  detached() { this.attachedTo = undefined; }
  paneViews() { return this.views; }
  protected abstract draw(target: CanvasTarget): void;
}

export class SuperTrendPrimitive extends SeriesCanvas {
  private points: readonly SuperTrendPoint[] = [];
  private config: Settings = {};
  set(points: readonly SuperTrendPoint[], config: Settings) {
    this.points = points;
    this.config = config;
    this.attachedTo?.requestUpdate();
  }
  protected draw(target: CanvasTarget) {
    if (!this.attachedTo || !this.points.length) return;
    const { chart, series } = this.attachedTo;
    const priceScale = series as ISeriesApi<'Candlestick'>;
    const timeScale = chart.timeScale();
    const visible = timeScale.getVisibleRange();
    if (typeof visible?.from !== 'number' || typeof visible.to !== 'number') return;
    const left = visible.from;
    const right = visible.to;
    target.useMediaCoordinateSpace(({ context }) => {
      let previous: { x: number; y: number; anchor: number; point: SuperTrendPoint } | undefined;
      const start = lowerBound(this.points, left);
      for (let i = Math.max(0, start - 1); i < this.points.length; i++) {
        const point = this.points[i];
        const x = timeScale.timeToCoordinate(point.time as UTCTimestamp);
        const value = point.trend === 1 ? point.up : point.down;
        const y = value === null ? null : priceScale.priceToCoordinate(value);
        const anchor = priceScale.priceToCoordinate(point.anchor);
        if (x === null || y === null || anchor === null) { previous = undefined; continue; }
        const color = String(this.config[point.trend === 1 ? 'stBull' : 'stBear']);
        if (previous?.point.trend === point.trend) {
          if (this.config.stHighlight) {
            const opacity = Math.round(2.55 * Number(this.config.stOpacity));
            context.fillStyle = color.slice(0, 7) + opacity.toString(16).padStart(2, '0');
            context.beginPath();
            context.moveTo(previous.x, previous.y);
            context.lineTo(x, y);
            context.lineTo(x, anchor);
            context.lineTo(previous.x, previous.anchor);
            context.closePath();
            context.fill();
          }
          context.strokeStyle = color;
          context.lineWidth = Number(this.config.stWidth);
          context.setLineDash(point.provisional ? [1, 4] : [4, 3]);
          context.beginPath();
          context.moveTo(previous.x, previous.y);
          context.lineTo(x, y);
          context.stroke();
        }
        if (point.changed && (this.config.stMarkers || this.config.stSignals)) {
          context.fillStyle = color;
          if (this.config.stMarkers) {
            context.beginPath();
            context.arc(x, y, 2.5, 0, Math.PI * 2);
            context.fill();
          }
          if (this.config.stSignals) {
            context.font = '9px sans-serif';
            context.textAlign = 'center';
            context.fillText(point.trend === 1 ? 'Buy' : 'Sell', x, y + (point.trend === 1 ? 13 : -7));
          }
        }
        previous = { x, y, anchor, point };
        if (point.time > right) break;
      }
    });
  }
}

export class SqueezeMarkers extends SeriesCanvas {
  private points: readonly SqueezePoint[] = [];
  private settings: Settings = {};
  set(points: readonly SqueezePoint[], settings: Settings) {
    this.points = points;
    this.settings = settings;
    this.attachedTo?.requestUpdate();
  }
  protected draw(target: CanvasTarget) {
    if (!this.attachedTo) return;
    const { chart, series } = this.attachedTo;
    const scale = chart.timeScale();
    const range = scale.getVisibleRange();
    const y = (series as ISeriesApi<'Histogram'>).priceToCoordinate(0);
    if (typeof range?.from !== 'number' || typeof range.to !== 'number') return;
    const from = range.from;
    const to = range.to;
    const half = Math.max(1, Math.min(3, scale.options().barSpacing / 3));
    target.useMediaCoordinateSpace(({ context }) => {
      context.font = '10px sans-serif';
      context.textAlign = 'left';
      context.fillStyle = tokens.colors.muted;
      context.fillText('Squeeze Momentum', 10, 14);
    });
    if (!this.settings.markers || y === null) return;
    target.useBitmapCoordinateSpace(({ context, horizontalPixelRatio, verticalPixelRatio }) => {
      const centerY = Math.round(y * verticalPixelRatio);
      const halfX = Math.max(1, Math.round(half * horizontalPixelRatio));
      const halfY = Math.max(1, Math.round(half * verticalPixelRatio));
      const width = Number(this.settings.markerWidth);
      const thicknessX = Math.max(1, Math.round(width * horizontalPixelRatio));
      const thicknessY = Math.max(1, Math.round(width * verticalPixelRatio));
      for (let i = lowerBound(this.points, from); i < this.points.length; i++) {
        const row = this.points[i];
        if (row.time > to) break;
        if (!row.squeeze) continue;
        const x = scale.timeToCoordinate(row.time as UTCTimestamp);
        if (x === null) continue;
        const centerX = Math.round(x * horizontalPixelRatio);
        context.fillStyle = String(this.settings[row.squeeze]);
        context.beginPath();
        context.rect(centerX - halfX, centerY - Math.floor(thicknessY / 2), 2 * halfX + 1, thicknessY);
        context.rect(centerX - Math.floor(thicknessX / 2), centerY - halfY, thicknessX, 2 * halfY + 1);
        context.fill();
      }
    });
  }
}

function lowerBound(points: readonly { time: number }[], time: number): number {
  let lo = 0;
  let hi = points.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (points[mid].time < time) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}
