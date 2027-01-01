import type { ReconciledCandle } from '../candleReconcile';

export interface VolumeProfileSettings {
  bins: number;
  valueArea: number;
  width: number;
  opacity: number;
  color: string;
  areaColor: string;
}
export const profileDefaults: VolumeProfileSettings = {
  bins: 28, valueArea: 70, width: .24, opacity: .5, color: '#557696', areaColor: '#67c7b6',
};
interface Bucket { low: number; high: number; volume: number }
export interface VolumeProfile { buckets: Bucket[]; poc: number; val: number; vah: number; volume: number; observations: number }

/** Model each positive-volume candle as uniform across [low, high]. Fully covered
 * bins use a cumulative difference array; partial bins receive their exact overlap. */
export function estimateVolumeProfile(rows: readonly ReconciledCandle[], bins: number, percent: number): VolumeProfile | null {
  const length = Math.max(4, Math.min(120, Math.round(bins)));
  let min = Infinity, max = -Infinity, observations = 0;
  for (const bar of rows) {
    if (!bar.volume || bar.volume <= 0) continue;
    min = Math.min(min, bar.low);
    max = Math.max(max, bar.high);
    observations++;
  }
  if (!observations) return null;
  const spread = max - min || Math.max(1e-9, Math.abs(min) * .000001);
  const width = spread / length;
  const edges = Array.from({ length: length + 1 }, (_, index) => min + index * width);
  const volume = new Float64Array(length);
  const full = new Float64Array(length + 1);
  for (const bar of rows) {
    const amount = bar.volume;
    if (!amount || amount <= 0) continue;
    const a = Math.min(length - 1, Math.floor((bar.low - min) / width));
    const b = Math.min(length - 1, Math.floor((bar.high - min) / width));
    if (a === b) { volume[a] += amount; continue; }
    const perPrice = amount / (bar.high - bar.low);
    volume[a] += (edges[a + 1] - bar.low) * perPrice;
    volume[b] += (bar.high - edges[b]) * perPrice;
    full[a + 1] += width * perPrice;
    full[b] -= width * perPrice;
  }
  let running = 0, total = 0, peak = 0;
  const buckets = edges.slice(0, -1).map((low, i) => {
    running += full[i];
    const amount = Math.max(0, volume[i] + running);
    total += amount;
    if (amount > volume[peak]) peak = i;
    volume[i] = amount;
    return { low, high: edges[i + 1], volume: amount };
  });
  let lower = peak, upper = peak, included = volume[peak];
  const required = total * Math.min(100, Math.max(1, percent)) / 100;
  while (included < required && (lower > 0 || upper < length - 1)) {
    const below = lower > 0 ? volume[lower - 1] : -1;
    const above = upper < length - 1 ? volume[upper + 1] : -1;
    if (above > below) included += volume[++upper];
    else included += volume[--lower];
  }
  return { buckets, volume: total, observations, poc: (edges[peak + 1] + edges[peak]) / 2, val: edges[lower], vah: edges[upper + 1] };
}
