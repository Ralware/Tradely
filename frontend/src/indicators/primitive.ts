// © LuxAlgo. Rendering adaptations under CC BY-NC-SA 4.0.
import type {
  IChartApi, IPrimitivePaneRenderer, IPrimitivePaneView, ISeriesApi,
  ISeriesPrimitive, Logical, SeriesAttachedParameter, UTCTimestamp,
} from 'lightweight-charts';
import type { ReconciledCandle } from '../components/charts/candleReconcile';
import type { MlmaPoint } from './mlma';
import type { Drawing } from './smc';
import type { Settings } from './preferences';

export class IndicatorPrimitive implements ISeriesPrimitive {
  private chart?: IChartApi;
  private series?: ISeriesApi<'Candlestick'>;
  private request?: () => void;
  private candles: readonly ReconciledCandle[] = [];
  private points: readonly MlmaPoint[] = [];
  private drawings: readonly Drawing[] = [];
  private style: Settings = {};
  private readonly view: readonly IPrimitivePaneView[] = [{
    renderer: () => ({ draw: target => this.draw(target) }),
  }];

  attached({ chart, series, requestUpdate }: SeriesAttachedParameter) {
    this.chart = chart;
    this.series = series as ISeriesApi<'Candlestick'>;
    this.request = requestUpdate;
  }

  detached() {
    this.chart = undefined;
    this.series = undefined;
    this.request = undefined;
  }

  paneViews() { return this.view; }

  set(candles: readonly ReconciledCandle[], points: readonly MlmaPoint[], drawings: readonly Drawing[], style: Settings) {
    this.candles = candles;
    this.points = points;
    this.drawings = drawings;
    this.style = style;
    this.request?.();
  }

  private draw(target: Parameters<IPrimitivePaneRenderer['draw']>[0]) {
    const scale = this.chart?.timeScale();
    const price = this.series;
    if (!scale || !price) return;
    const range = scale.getVisibleLogicalRange();
    if (!range) return;
    const x = (index: number) => index < this.candles.length
      ? scale.timeToCoordinate(this.candles[index].time as UTCTimestamp)
      : scale.logicalToCoordinate(index as Logical);
    target.useMediaCoordinateSpace(({ context, mediaSize }) => {
      context.save();
      const from = Math.floor(range.from) - 1;
      const to = Math.ceil(range.to) + 1;
      const size = (labelSize?: string) => labelSize === 'Tiny' ? 8 : labelSize === 'Normal' ? 12 : 10;
      for (const drawing of this.drawings) {
        if (drawing.to < from && !(drawing.extend && drawing.type === 'box') || drawing.from > to) continue;
        const left = x(drawing.from);
        const right = drawing.extend && drawing.type === 'box' ? mediaSize.width : x(drawing.to);
        const y = price.priceToCoordinate(drawing.y);
        const end = price.priceToCoordinate(drawing.endY ?? drawing.y);
        if (left === null || right === null || y === null || end === null) continue;
        context.strokeStyle = context.fillStyle = drawing.color;
        context.lineWidth = 1;
        context.setLineDash(drawing.style === 'Dotted' ? [1, 3] : drawing.style === 'Dashed' ? [5, 4] : []);
        if (drawing.type === 'box') {
          context.fillRect(Math.min(left, right), Math.min(y, end), Math.abs(right - left), Math.abs(end - y));
        } else if (drawing.type === 'line') {
          context.beginPath();
          context.moveTo(left, y);
          context.lineTo(right, end);
          context.stroke();
        }
        if (drawing.label) {
          context.font = size(drawing.size) + 'px sans-serif';
          const labelX = drawing.extend ? right : (left + right) / 2;
          context.textAlign = drawing.extend ? 'right' : 'center';
          if (drawing.type === 'box') context.fillStyle = drawing.color.slice(0, 7);
          context.fillText(drawing.label, labelX, drawing.below ? end + 12 : end - 4);
        }
      }
      context.setLineDash([]);
      const shift = this.candles.length - this.points.length;
      let previous: { x: number; center: number; upper: number | null; lower: number | null } | undefined;
      const coordinate = (value: number | null) => value === null || !Number.isFinite(value) ? null : price.priceToCoordinate(value);
      const stroke = (left: number, y: number, right: number, end: number, color: string, width = 1) => {
        context.strokeStyle = color;
        context.lineWidth = width;
        context.beginPath();
        context.moveTo(left, y);
        context.lineTo(right, end);
        context.stroke();
      };
      for (let i = Math.max(0, from - shift); i < Math.min(this.points.length, to - shift + 1); i++) {
        const point = this.points[i];
        const right = scale.timeToCoordinate(point.time as UTCTimestamp);
        const center = coordinate(point.value);
        if (right === null || center === null) {
          previous = undefined;
          continue;
        }
        const upper = coordinate(point.upper);
        const lower = coordinate(point.lower);
        const trend = String(this.style[point.bullish ? 'bull' : 'bear']);
        if (previous) {
          for (const [side, level, prior] of [
            ['upper', upper, previous.upper], ['lower', lower, previous.lower],
          ] as const) {
            if (level === null || prior === null) continue;
            const color = String(this.style[side]);
            if (this.style.shade && (level !== center || prior !== previous.center)) {
              const gradient = context.createLinearGradient(0, (level + prior) / 2, 0, (center + previous.center) / 2);
              gradient.addColorStop(0, color);
              gradient.addColorStop(1, color.slice(0, 7) + '00');
              context.fillStyle = gradient;
              context.beginPath();
              context.moveTo(previous.x, prior);
              context.lineTo(right, level);
              context.lineTo(right, center);
              context.lineTo(previous.x, previous.center);
              context.closePath();
              context.fill();
            }
            if (this.style[side + 'Line']) stroke(previous.x, prior, right, level, color);
          }
          if (this.style.line) stroke(previous.x, previous.center, right, center, trend, Number(this.style.width));
        }
        if (point.changed && this.style.circles) {
          context.fillStyle = trend;
          context.beginPath();
          context.arc(right, center, Number(this.style.radius), 0, Math.PI * 2);
          context.fill();
        }
        previous = { x: right, center, upper, lower };
      }
      context.restore();
    });
  }
}
