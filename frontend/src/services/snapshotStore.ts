import { analyticsMemory, estimateAnalyticsBytes } from './analyticsMemory';
import { ANALYTICS_SCHEMA_VERSION, isDatasetIdentity, samePolicy } from './datasetIdentity';

export type PreparedSnapshot = Record<string, any> & {
  instrument?: { instrument_id?: string };
  interval: string;
  fingerprint: string;
  generated_at: string;
};

export type SnapshotManifestItem = {
  instrument_id: string;
  interval: string;
  status: string;
  snapshot_id?: string | null;
  fingerprint?: string | null;
  generated_at?: string | null;
  latest_candle_at?: string | null;
  candle_count?: number;
  last_error?: string | null;
};

type Listener = () => void;
const snapshots = new Map<string, PreparedSnapshot>();
const manifests = new Map<string, SnapshotManifestItem>();
const listeners = new Map<string, Set<Listener>>();
const manifestListeners = new Set<Listener>();
const key = (instrumentId: string, interval: string) => `${instrumentId}\u0000${interval}`;
const budgetKey = (id: string) => `snapshot:${id}`;
const MAX_MANIFEST_ITEMS = 1500;

function notify(id: string, interval: string): void {
  listeners.get(key(id, interval))?.forEach((listener) => listener());
}

function snapshotTime(snapshot: PreparedSnapshot | undefined): number {
  if (!snapshot) return Number.NaN;
  const value =
    snapshot.provenance?.latest_candle_timestamp
    ?? snapshot.analysis?.as_of
    ?? snapshot.generated_at;
  return typeof value === 'string' ? Date.parse(value) : Number.NaN;
}

function generatedTime(snapshot: PreparedSnapshot | undefined): number {
  return typeof snapshot?.generated_at === 'string'
    ? Date.parse(snapshot.generated_at)
    : Number.NaN;
}

function olderRevision(observed: number, generated: number, previousObserved: number, previousGenerated: number): boolean {
  if (Number.isFinite(previousObserved)) {
    if (!Number.isFinite(observed) || observed < previousObserved) return true;
    if (observed > previousObserved) return false;
  }
  return Number.isFinite(previousGenerated) && (!Number.isFinite(generated) || generated < previousGenerated);
}

export function isOlderSnapshot(snapshot: PreparedSnapshot, existing?: PreparedSnapshot): boolean {
  const nextBasis = snapshot.provenance;
  const oldBasis = existing?.provenance;
  if (isDatasetIdentity(nextBasis) && isDatasetIdentity(oldBasis)) {
    if (!samePolicy(nextBasis, oldBasis)) return false;
    if (nextBasis.dataset_revision !== oldBasis.dataset_revision) return nextBasis.dataset_revision < oldBasis.dataset_revision;
  }
  return olderRevision(snapshotTime(snapshot), generatedTime(snapshot), snapshotTime(existing), generatedTime(existing));
}

function saveManifest(id: string, item: SnapshotManifestItem): void {
  manifests.delete(id);
  manifests.set(id, item);
  if (manifests.size > MAX_MANIFEST_ITEMS) {
    const oldest = manifests.keys().next().value;
    if (oldest !== undefined) manifests.delete(oldest);
  }
}

export const snapshotStore = {
  getSnapshot(instrumentId: string, interval: string): PreparedSnapshot | undefined {
    const id = key(instrumentId, interval);
    const snapshot = snapshots.get(id);
    if (snapshot) analyticsMemory.touch(budgetKey(id));
    return snapshot;
  },
  setSnapshot(instrumentId: string, interval: string, snapshot: PreparedSnapshot): void {
    if (snapshot.schema_version !== ANALYTICS_SCHEMA_VERSION || snapshot.interval !== interval
      || snapshot.provenance?.instrument_id !== instrumentId || !isDatasetIdentity(snapshot.provenance)
      || snapshot.provenance.price_basis_status === 'pending') return;
    const itemKey = key(instrumentId, interval);
    const existing = snapshots.get(itemKey);
    // A late/queued response must never roll the chart back to older candles.
    if (existing === snapshot || isOlderSnapshot(snapshot, existing)) return;
    const previous = manifests.get(itemKey);
    if (!existing && previous?.status === 'READY'
      && olderRevision(snapshotTime(snapshot), generatedTime(snapshot),
        Date.parse(previous.latest_candle_at ?? ''), Date.parse(previous.generated_at ?? ''))) return;
    if (!analyticsMemory.reserve(budgetKey(itemKey), {
      bytes: estimateAnalyticsBytes(snapshot),
      evict: () => snapshots.delete(itemKey),
      pinned: () => listeners.has(itemKey),
    })) return;
    snapshots.set(itemKey, snapshot);
    saveManifest(itemKey, {
      ...previous, instrument_id: instrumentId, interval, status: 'READY',
      snapshot_id: snapshot.snapshot_id, fingerprint: snapshot.fingerprint,
      generated_at: snapshot.generated_at,
      latest_candle_at: snapshot.provenance?.latest_candle_timestamp,
      candle_count: snapshot.provenance?.candle_count,
    });
    notify(instrumentId, interval);
    manifestListeners.forEach((listener) => listener());
  },
  updateSnapshot(instrumentId: string, interval: string, update: Partial<PreparedSnapshot>): void {
    const current = snapshots.get(key(instrumentId, interval));
    if (current) this.setSnapshot(instrumentId, interval, { ...current, ...update });
  },
  invalidateSnapshot(instrumentId: string, interval: string): void {
    const id = key(instrumentId, interval);
    snapshots.delete(id);
    analyticsMemory.remove(budgetKey(id));
    notify(instrumentId, interval);
  },
  getManifestItem(instrumentId: string, interval: string): SnapshotManifestItem | undefined {
    return manifests.get(key(instrumentId, interval));
  },
  getManifest(instrumentId?: string): SnapshotManifestItem[] {
    return [...manifests.values()].filter((item) => !instrumentId || item.instrument_id === instrumentId);
  },
  setManifest(items: SnapshotManifestItem[]): void {
    for (const item of items) {
      const id = key(item.instrument_id, item.interval);
      const previous = manifests.get(id);
      if (previous?.status === 'READY' && item.status === 'READY'
        && olderRevision(Date.parse(item.latest_candle_at ?? ''), Date.parse(item.generated_at ?? ''),
          Date.parse(previous.latest_candle_at ?? ''), Date.parse(previous.generated_at ?? ''))) continue;
      saveManifest(id, item);
    }
    manifestListeners.forEach((listener) => listener());
  },
  subscribe(instrumentId: string, interval: string, listener: Listener): () => void {
    const itemKey = key(instrumentId, interval);
    const bucket = listeners.get(itemKey) ?? new Set<Listener>();
    bucket.add(listener);
    listeners.set(itemKey, bucket);
    return () => { bucket.delete(listener); if (!bucket.size) listeners.delete(itemKey); };
  },
  subscribeManifest(listener: Listener): () => void {
    manifestListeners.add(listener);
    return () => manifestListeners.delete(listener);
  },
  clear(): void {
    for (const id of snapshots.keys()) analyticsMemory.remove(budgetKey(id));
    snapshots.clear();
    manifests.clear();
    listeners.forEach((bucket) => bucket.forEach((listener) => listener()));
    manifestListeners.forEach((listener) => listener());
  },
};
