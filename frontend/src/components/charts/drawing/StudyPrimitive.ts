import type { IPanePrimitive, IPanePrimitivePaneView, IPrimitivePaneRenderer, PaneAttachedParameter, Time } from 'lightweight-charts';
import type { CanvasRenderingTarget2D } from 'fancy-canvas';
import type { ReconciledCandle } from '../candleReconcile';
import { timeCoordinate, type DrawingSurface } from './DrawingPrimitive';
import { estimateVolumeProfile, type VolumeProfile, type VolumeProfileSettings } from './volumeProfile';
import type { SessionSpan } from './chartSessions';
import type { Drawing } from './drawingStore';

interface Region { start: number; end: number; right: number; width: number; visible: boolean }
interface StudyData {
  candles: readonly ReconciledCandle[];
  visibleProfile: boolean;
  fixedProfiles: readonly Drawing[];
  profile: VolumeProfileSettings;
  sessions: readonly SessionSpan[];
  opacity: number;
  labels: boolean;
  alertLines: readonly { price: number; color: string }[];
}

const formatPrice = new Intl.NumberFormat(undefined, { maximumSignificantDigits: 7 });

/** Decorations share SuperView's actual time and price scales and do not affect autoscale. */
export class StudyPrimitive implements IPanePrimitive<Time>, IPrimitivePaneRenderer {
  private repaint?: () => void;
  private data?: StudyData;
  private readonly cache = new Map<string, VolumeProfile | null>();
  private readonly views: IPanePrimitivePaneView[] = [{ zOrder: () => 'bottom', renderer: () => this }];

  constructor(private readonly surface: DrawingSurface) {}
  attached({ requestUpdate }: PaneAttachedParameter<Time>) { this.repaint = requestUpdate; }
  detached() { this.repaint = undefined; }
  paneViews() { return this.views; }

  set(data: StudyData) {
    if (this.data?.candles !== data.candles || this.data.profile?.bins !== data.profile.bins
      || this.data.profile?.valueArea !== data.profile.valueArea) this.cache.clear();
    this.data = data;
    this.repaint?.();
  }

  draw(target: CanvasRenderingTarget2D) {
    const group = this.data;
    if (!group || !group.candles.length) return;
    const { surface } = this;
    const { candles, profile } = group;
    const timeScale = surface.chart.timeScale();
    const visible = timeScale.getVisibleLogicalRange();
    if (!visible) return;
    const beginning = Math.max(0, Math.ceil(visible.from));
    const ending = Math.min(candles.length - 1, Math.floor(visible.to));
    const spacing = timeScale.options().barSpacing;
    const first = candles[beginning]?.time ?? -Infinity;
    const last = candles[ending]?.time ?? Infinity;

    target.useMediaCoordinateSpace(({ context: ctx, mediaSize: size }) => {
      ctx.save();
      ctx.font = '11px system-ui, sans-serif';
      ctx.textBaseline = 'top';
      for (const span of group.sessions) {
        if (span.start > last) break;
        if (span.end < first) continue;
        const left = timeCoordinate(surface, candles, span.start);
        const right = timeCoordinate(surface, candles, span.end);
        if (left === null || right === null) continue;
        ctx.fillStyle = span.color;
        ctx.globalAlpha = group.opacity;
        ctx.fillRect(left - spacing / 2, 0, right - left + spacing, size.height);
        if (group.labels && right - left + spacing >= ctx.measureText(span.label).width + 12) {
          ctx.globalAlpha = .72;
          ctx.fillText(span.label, Math.max(5, left - spacing / 2 + 6), 27);
        }
      }
      const regions: Region[] = group.visibleProfile && ending >= beginning
        ? [{ start: beginning, end: ending + 1, right: size.width, width: size.width * profile.width, visible: true }] : [];
      for (const drawing of group.fixedProfiles) {
        const low = Math.min(drawing.anchors[0].time, drawing.anchors[1].time);
        const high = Math.max(drawing.anchors[0].time, drawing.anchors[1].time);
        if (high < first || low > last) continue;
        const index = candles.findIndex(row => row.time >= low);
        const end = findEnd(candles, high);
        const x = timeCoordinate(surface, candles, low);
        const y = timeCoordinate(surface, candles, high);
        if (index < 0 || end <= index || x === null || y === null) continue;
        const width = Math.max(spacing * .5, Math.min(size.width * profile.width, (y - x + spacing) * .8));
        regions.push({ start: index, end, right: y + spacing / 2, width, visible: false });
      }
      for (const region of regions) {
        const key = region.start + ':' + region.end;
        if (!this.cache.has(key)) {
          if (this.cache.size > 30) this.cache.clear();
          this.cache.set(key, estimateVolumeProfile(candles.slice(region.start, region.end), profile.bins, profile.valueArea));
        }
        const calculated = this.cache.get(key);
        if (calculated) this.drawProfile(ctx, region, calculated, profile);
        if (region.visible || !calculated) {
          const label = calculated ? 'Volume profile · OHLCV estimate' : 'Volume profile · no reported volume';
          ctx.fillStyle = '#aebdcb';
          ctx.globalAlpha = .9;
          ctx.fillText(label, Math.max(5, Math.min(size.width, region.right) - ctx.measureText(label).width - 9), region.visible ? 8 : size.height - 32);
        }
      }
      for (const alert of group.alertLines) {
        const y = surface.priceScale.priceToCoordinate(alert.price);
        if (y === null || y < 0 || y >= size.height) continue;
        ctx.globalAlpha = .85;
        ctx.strokeStyle = alert.color;
        ctx.fillStyle = alert.color;
        ctx.setLineDash([3, 6]);
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(size.width, y);
        ctx.stroke();
        ctx.fillText('Alert ' + formatPrice.format(alert.price), 7, Math.max(0, y - 15));
      }
      ctx.restore();
    });
  }

  private drawProfile(ctx: CanvasRenderingContext2D, region: Region, result: VolumeProfile, options: VolumeProfileSettings) {
    const max = Math.max(...result.buckets.map(bucket => bucket.volume));
    if (!max) return;
    const toY = (price: number) => this.surface.priceScale.priceToCoordinate(price);
    for (const bucket of result.buckets) {
      if (!bucket.volume) continue;
      const top = toY(bucket.high);
      const bottom = toY(bucket.low);
      if (top === null || bottom === null) continue;
      const width = bucket.volume / max * region.width;
      ctx.globalAlpha = options.opacity;
      ctx.fillStyle = bucket.low >= result.val && bucket.high <= result.vah ? options.areaColor : options.color;
      ctx.fillRect(region.right - width, top, width, Math.max(1, bottom - top - 1));
    }
    for (const [name, value] of [['VAH', result.vah], ['POC', result.poc], ['VAL', result.val]] as const) {
      const y = toY(value);
      if (y === null) continue;
      ctx.lineWidth = name === 'POC' ? 1.5 : 1;
      ctx.setLineDash(name === 'POC' ? [] : [3, 4]);
      ctx.strokeStyle = ctx.fillStyle = name === 'POC' ? '#f7cf87' : '#a3b5c7';
      ctx.globalAlpha = .88;
      ctx.beginPath();
      ctx.moveTo(region.right - region.width, y);
      ctx.lineTo(region.right, y);
      ctx.stroke();
      ctx.fillText(name + ' ' + formatPrice.format(value), Math.max(4, region.right - region.width + 4), y + 2);
    }
  }
}

function findEnd(candles: readonly ReconciledCandle[], time: number): number {
  let lo = 0, hi = candles.length;
  while (lo < hi) {
    const middle = (lo + hi) >>> 1;
    if (candles[middle].time <= time) lo = middle + 1;
    else hi = middle;
  }
  return lo;
}
