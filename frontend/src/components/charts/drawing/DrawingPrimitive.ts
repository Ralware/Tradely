import type {
  IChartApi, IPaneApi, IPanePrimitive, IPanePrimitivePaneView, IPrimitivePaneRenderer, Logical, PaneAttachedParameter, Time, UTCTimestamp,
} from 'lightweight-charts';
import type { CanvasRenderingTarget2D } from 'fancy-canvas';
import type { ReconciledCandle } from '../candleReconcile';
import { drawingLabels, positionMetrics, type Anchor, type Drawing, type DrawingKind } from './drawingStore';

export interface DrawingSurface {
  chart: IChartApi;
  pane: IPaneApi<Time>;
  priceScale: { coordinateToPrice(y: number): number | null; priceToCoordinate(price: number): number | null };
}
export interface Point { x: number; y: number }
interface Size { width: number; height: number }
interface Segment { a: Point; b: Point; color?: string }
interface Box { a: Point; b: Point; color?: string; alpha?: number }
interface Label { point: Point; content: string }
interface Geometry { anchors: Point[]; segments: Segment[]; boxes: Box[]; labels: Label[] }
export interface DrawHit { item: Drawing; handle?: number }

const number = new Intl.NumberFormat(undefined, { maximumSignificantDigits: 8 });
const decimal = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2, signDisplay: 'exceptZero' });
const annotationKinds = new Set<DrawingKind>(['text', 'anchoredText', 'priceLabel', 'note']);

function candleIndex(candles: readonly ReconciledCandle[], time: number): number {
  let lower = 0, upper = candles.length;
  while (lower < upper) {
    const middle = (lower + upper) >>> 1;
    if (candles[middle].time < time) lower = middle + 1;
    else upper = middle;
  }
  return lower;
}

export function timeCoordinate(surface: DrawingSurface, candles: readonly ReconciledCandle[], time: number): number | null {
  if (!candles.length) return null;
  const scale = surface.chart.timeScale();
  const exact = scale.timeToCoordinate(time as UTCTimestamp);
  if (exact !== null) return exact;
  const upper = candleIndex(candles, time);
  if (candles.length === 1) return scale.timeToCoordinate(candles[0].time as UTCTimestamp);
  if (upper === 0 || upper === candles.length) {
    const nearest = upper === 0 ? 0 : candles.length - 1;
    const adjacent = upper === 0 ? 1 : nearest - 1;
    const period = Math.abs(candles[nearest].time - candles[adjacent].time);
    const offset = (time - candles[nearest].time) / Math.max(1, period);
    return scale.logicalToCoordinate((nearest + offset) as Logical);
  }
  const before = candles[upper - 1].time;
  const after = candles[upper].time;
  return scale.logicalToCoordinate((upper - 1 + (time - before) / (after - before)) as Logical);
}

export function candleAtX(surface: DrawingSurface, candles: readonly ReconciledCandle[], x: number): ReconciledCandle | undefined {
  const logical = surface.chart.timeScale().coordinateToLogical(x);
  if (logical === null) return undefined;
  return candles[Math.max(0, Math.min(candles.length - 1, Math.round(logical)))];
}

export function pointInPane(surface: DrawingSurface, event: MouseEvent): Point | null {
  const bounds = surface.pane.getHTMLElement()?.getBoundingClientRect();
  if (!bounds || !bounds.width || !bounds.height) return null;
  const { chart, pane } = surface;
  const size = chart.paneSize(pane.paneIndex());
  const leftScale = chart.priceScale('left', pane.paneIndex()).width();
  const x = (event.clientX - bounds.left) * ((size.width + leftScale + chart.priceScale('right', pane.paneIndex()).width()) / bounds.width) - leftScale;
  const y = (event.clientY - bounds.top) * (size.height / bounds.height);
  return { x, y };
}

export function containsPoint(point: Point, size: Size): boolean {
  return point.x >= 0 && point.y >= 0 && point.x < size.width && point.y < size.height;
}

function duration(seconds: number): string {
  if (seconds >= 86400) return (seconds / 86400).toFixed(1).replace(/\.0$/, '') + 'd';
  if (seconds >= 3600) return (seconds / 3600).toFixed(1).replace(/\.0$/, '') + 'h';
  if (seconds >= 60) return (seconds / 60).toFixed(1).replace(/\.0$/, '') + 'm';
  return seconds + 's';
}

function geometry(item: Drawing, anchors: Point[], size: Size, candles: readonly ReconciledCandle[]): Geometry {
  const [a, b = a, c = b] = anchors;
  const [first, second = first, third = second] = item.anchors;
  const segments: Segment[] = [], boxes: Box[] = [], labels: Label[] = [];
  const extend = (start: Point, end: Point) => {
    if (Math.abs(end.x - start.x) < .01) {
      segments.push({ a: start, b: end });
      return;
    }
    const ordinate = (x: number) => start.y + (x - start.x) * (end.y - start.y) / (end.x - start.x);
    const ltr = start.x < end.x;
    const startEdge = ltr ? (item.style.extendLeft ? 0 : start.x) : (item.style.extendRight ? size.width : start.x);
    const endEdge = ltr ? (item.style.extendRight ? size.width : end.x) : (item.style.extendLeft ? 0 : end.x);
    segments.push({ a: { x: startEdge, y: ordinate(startEdge) }, b: { x: endEdge, y: ordinate(endEdge) } });
  };
  const box = (p: Point, q: Point) => boxes.push({ a: p, b: q });
  const label = (point: Point, content: string) => labels.push({ point, content });
  const change = second.price - first.price;
  const percentage = first.price ? decimal.format(change / Math.abs(first.price) * 100) + '%' : 'Percentage unavailable';
  const changeLabel = (change > 0 ? '+' : '') + number.format(change);
  const times = [first.time, second.time].sort((x, y) => x - y);
  const count = Math.abs(candleIndex(candles, times[1]) - candleIndex(candles, times[0])) + 1;
  const elapsed = duration(times[1] - times[0]);

  switch (item.kind) {
    case 'horizontal': segments.push({ a: { x: 0, y: a.y }, b: { x: size.width, y: a.y } }); break;
    case 'horizontalRay': segments.push({ a: { x: item.style.extendLeft ? 0 : a.x, y: a.y },
      b: { x: item.style.extendRight ? size.width : Math.min(size.width, a.x + 34), y: a.y } }); break;
    case 'vertical': segments.push({ a: { x: a.x, y: 0 }, b: { x: a.x, y: size.height } }); break;
    case 'trend':
    case 'extended':
    case 'ray': extend(a, b); break;
    case 'channel': {
      extend(a, b);
      const baseline = Math.abs(a.x - b.x) < .01 ? a.y : a.y + (c.x - a.x) * (b.y - a.y) / (b.x - a.x);
      const offset = c.y - baseline;
      extend({ x: a.x, y: a.y + offset }, { x: b.x, y: b.y + offset });
      break;
    }
    case 'rectangle': box(a, b); break;
    case 'zone':
      box({ x: item.style.extendLeft ? 0 : Math.min(a.x, b.x), y: a.y },
        { x: item.style.extendRight ? size.width : Math.max(a.x, b.x), y: b.y });
      break;
    case 'highlight': box({ x: a.x, y: 0 }, { x: b.x, y: size.height }); break;
    case 'text':
    case 'anchoredText':
    case 'note':
    case 'priceLabel':
      if (item.kind !== 'text') {
        const b = { x: a.x + 15, y: a.y - 15 };
        segments.push({ a, b });
        label(b, item.kind === 'priceLabel' ? item.text || number.format(first.price) : item.text || drawingLabels[item.kind]);
      } else label(a, item.text || 'Text');
      break;
    case 'priceRange':
      segments.push({ a, b: { x: a.x, y: b.y } });
      label({ x: a.x, y: (a.y + b.y) / 2 }, changeLabel + ' · ' + percentage);
      break;
    case 'dateRange':
    case 'elapsed':
    case 'candleCount':
      segments.push({ a, b: { x: b.x, y: a.y } });
      label({ x: (a.x + b.x) / 2, y: a.y }, item.kind === 'candleCount' ? count + ' bars'
        : item.kind === 'elapsed' ? elapsed : count + ' bars · ' + elapsed);
      break;
    case 'percentage':
      segments.push({ a, b });
      label({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, percentage);
      break;
    case 'priceDateRange':
      box(a, b);
      label({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, percentage + ' · ' + count + ' bars · ' + elapsed);
      break;
    case 'long':
    case 'short': {
      const right = Math.max(a.x + 34, b.x, c.x);
      boxes.push({ a, b: { x: right, y: b.y }, color: '#ee8194' }, { a, b: { x: right, y: c.y }, color: '#64cdb4' });
      segments.push({ a, b: { x: right, y: a.y } });
      const result = positionMetrics(item.kind, first.price, second.price, third.price);
      label({ x: right, y: b.y }, 'Stop ' + number.format(second.price) + (result ? ' · ' + number.format(result.risk) + ' (' + decimal.format(-(result.riskPercent ?? 0)) + '%)' : ''));
      label({ x: right, y: c.y }, 'Target ' + number.format(third.price) + (result ? ' · ' + number.format(result.reward) + ' (' + decimal.format(result.rewardPercent ?? 0) + '%)' : ''));
      label({ x: right, y: a.y }, 'Entry ' + number.format(first.price) + (result ? ' · R/R ' + result.ratio.toFixed(2) : ' · Check stop and target'));
      break;
    }
    case 'fixedProfile':
      boxes.push({ a: { x: a.x, y: 0 }, b: { x: b.x, y: size.height }, alpha: .05 });
      label({ x: Math.min(a.x, b.x), y: size.height - 16 }, 'Fixed profile (estimated)');
      break;
  }
  return { anchors, segments, boxes, labels };
}

function segmentDistance(p: Point, segment: Segment): number {
  const { a, b } = segment;
  const dx = b.x - a.x, dy = b.y - a.y;
  const length = dx * dx + dy * dy;
  const ratio = length ? Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / length)) : 0;
  return Math.hypot(p.x - a.x - ratio * dx, p.y - a.y - ratio * dy);
}

function paintedLabel(ctx: CanvasRenderingContext2D, label: Label, size: Size, opacity: number, color: string) {
  if (label.point.x < -10 || label.point.x > size.width + 10 || label.point.y < -10 || label.point.y > size.height + 10) return;
  ctx.font = '12px system-ui, sans-serif';
  ctx.textBaseline = 'middle';
  const width = Math.min(size.width - 8, ctx.measureText(label.content).width + 12);
  if (width <= 12) return;
  const x = Math.max(4, Math.min(label.point.x + 7, size.width - width - 4));
  const y = Math.max(11, Math.min(label.point.y, size.height - 11));
  ctx.globalAlpha = Math.max(.65, opacity);
  ctx.fillStyle = '#101720';
  ctx.beginPath();
  ctx.roundRect(x, y - 10, width, 20, 4);
  ctx.fill();
  ctx.fillStyle = color;
  ctx.fillText(label.content, x + 6, y, width - 12);
}

export class DrawingPrimitive implements IPanePrimitive<Time>, IPrimitivePaneRenderer {
  private update?: () => void;
  private items: readonly Drawing[] = [];
  private candles: readonly ReconciledCandle[] = [];
  private selectedId?: string;
  private preview?: Drawing;
  private snap?: Anchor;
  private readonly views: IPanePrimitivePaneView[] = [{ zOrder: () => 'top', renderer: () => this }];

  constructor(private readonly surface: DrawingSurface) {}
  attached({ requestUpdate }: PaneAttachedParameter<Time>) { this.update = requestUpdate; }
  detached() { this.update = undefined; }
  paneViews() { return this.views; }

  set(items: readonly Drawing[], candles: readonly ReconciledCandle[], selectedId?: string) {
    this.items = items.filter(item => item.visible).sort((a, b) => a.layer - b.layer);
    this.candles = candles;
    this.selectedId = selectedId;
    this.update?.();
  }

  setPreview(preview?: Drawing, snap?: Anchor) {
    this.preview = preview;
    this.snap = snap;
    this.update?.();
  }

  toPoint(anchor: Anchor): Point | null {
    const x = timeCoordinate(this.surface, this.candles, anchor.time);
    const y = this.surface.priceScale.priceToCoordinate(anchor.price);
    return x === null || y === null || !this.candles.length ? null : { x, y };
  }

  toAnchor(point: Point, magnet: boolean, excludeId?: string): { anchor: Anchor; snapped: boolean } | null {
    const candle = candleAtX(this.surface, this.candles, point.x);
    const price = this.surface.priceScale.coordinateToPrice(point.y);
    if (!candle || price === null) return null;
    const anchor = { time: candle.time, price };
    if (!magnet) return { anchor, snapped: false };
    const candidates = [candle.open, candle.high, candle.low, candle.close].map(price => ({ time: candle.time, price }));
    for (const item of this.items) if (item.id !== excludeId) candidates.push(...item.anchors);
    let nearest: Anchor | null = null;
    let distance = 13;
    for (const candidate of candidates) {
      const projected = this.toPoint(candidate);
      if (!projected) continue;
      const d = Math.hypot(point.x - projected.x, point.y - projected.y);
      if (d < distance) { nearest = candidate; distance = d; }
    }
    return nearest ? { anchor: nearest, snapped: true } : { anchor, snapped: false };
  }

  private toGeometry(item: Drawing, size: Size) {
    const anchors = item.anchors.map(anchor => this.toPoint(anchor));
    if (!anchors.every((point): point is Point => point !== null)) return null;
    return geometry(item, anchors, size, this.candles);
  }

  hit(point: Point, size: Size): DrawHit | undefined {
    const ordered = this.items.slice().reverse();
    for (const item of ordered) {
      const area = this.toGeometry(item, size);
      if (!area) continue;
      if (item.id === this.selectedId) {
        const handle = area.anchors.findIndex(p => Math.hypot(point.x - p.x, point.y - p.y) <= 9);
        if (handle >= 0) return { item, handle };
      }
      const { x, y } = point;
      if (area.segments.some(segment => segmentDistance(point, segment) <= 7)
        || area.boxes.some(({ a, b }) => x >= Math.min(a.x, b.x) - 4 && x <= Math.max(a.x, b.x) + 4
          && y >= Math.min(a.y, b.y) - 4 && y <= Math.max(a.y, b.y) + 4)
        || (annotationKinds.has(item.kind) && area.labels.some(label => Math.abs(y - label.point.y) < 11
          && x >= label.point.x - 7 && x < label.point.x + Math.min(140, label.content.length * 8 + 18)))) return { item };
    }
    return undefined;
  }

  draw(target: CanvasRenderingTarget2D): void {
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      ctx.save();
      const draw = (item: Drawing, selected: boolean, preview: boolean) => {
        const area = this.toGeometry(item, mediaSize);
        if (!area) return;
        const { color, width, pattern, opacity } = item.style;
        ctx.lineWidth = width;
        ctx.setLineDash(preview || pattern === 'dash' ? [6, 4] : pattern === 'dot' ? [1, 4] : []);
        for (const box of area.boxes) {
          const x = Math.min(box.a.x, box.b.x), y = Math.min(box.a.y, box.b.y);
          const w = Math.abs(box.b.x - box.a.x), h = Math.abs(box.b.y - box.a.y);
          ctx.fillStyle = ctx.strokeStyle = box.color ?? color;
          ctx.globalAlpha = (box.alpha ?? .16) * opacity;
          ctx.fillRect(x, y, w, h);
          ctx.globalAlpha = opacity;
          ctx.strokeRect(x, y, w, h);
        }
        for (const segment of area.segments) {
          ctx.globalAlpha = opacity;
          ctx.strokeStyle = segment.color ?? color;
          ctx.beginPath();
          ctx.moveTo(segment.a.x, segment.a.y);
          ctx.lineTo(segment.b.x, segment.b.y);
          ctx.stroke();
        }
        for (const label of area.labels) paintedLabel(ctx, label, mediaSize, opacity, color);
        if (!selected || item.locked) return;
        ctx.setLineDash([]);
        ctx.globalAlpha = 1;
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = color;
        ctx.fillStyle = '#101720';
        for (const anchor of area.anchors) {
          ctx.beginPath();
          ctx.arc(anchor.x, anchor.y, 4.5, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        }
      };
      for (const item of this.items) if (item.id !== this.preview?.id) draw(item, item.id === this.selectedId, false);
      if (this.preview) draw(this.preview, true, true);
      const snap = this.snap && this.toPoint(this.snap);
      if (snap) {
        ctx.globalAlpha = 1;
        ctx.setLineDash([]);
        ctx.strokeStyle = '#f6cd7a';
        ctx.lineWidth = 1.5;
        ctx.strokeRect(snap.x - 5, snap.y - 5, 10, 10);
      }
      ctx.restore();
    });
  }
}
