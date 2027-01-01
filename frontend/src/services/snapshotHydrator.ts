import { apiRequest } from './api';
import { ANALYTICS_SCHEMA_VERSION, isCompleteSnapshot } from './analyticsSnapshotLoader';
import { portfolioService } from './portfolioService';
import { snapshotDatabase } from './snapshotDatabase';
import type { PreparedSnapshot, SnapshotManifestItem } from './snapshotStore';
import { snapshotStore } from './snapshotStore';
import { isDatasetIdentity, readDataset, sameDataset } from './datasetIdentity';

type ManifestResponse = { items: SnapshotManifestItem[] };
type Progress = {
  phase: 'idle' | 'manifest' | 'hydrating' | 'ready' | 'error';
  total: number;
  completed: number;
  errors: string[];
  startedAt?: number;
  durationMs?: number;
};

const listeners = new Set<() => void>();
let progress: Progress = { phase: 'idle', total: 0, completed: 0, errors: [] };
let started: Promise<void> | undefined;
let refreshTimer: ReturnType<typeof setInterval> | undefined;
let syncing: Promise<void> | undefined;
let lastSyncAt = 0;
let generation = 0;
let visibilityBound = false;

/** In-flight downloads keyed by identity, so two pollers share one request. */
const downloadInFlight = new Map<string, Promise<PreparedSnapshot>>();

const notify = () => listeners.forEach((listener) => listener());
function setProgress(next: Progress): void {
  progress = next;
  notify();
}
function identityKey(instrumentId: string, interval: string): string {
  return `${instrumentId}\u0000${interval}`;
}

async function runPool<T>(
  items: T[],
  concurrency: number,
  task: (item: T, index: number) => Promise<void>,
): Promise<void> {
  let index = 0;
  await Promise.all(
    Array.from({ length: Math.min(concurrency, items.length) }, async () => {
      while (index < items.length) {
        const current = index++;
        const item = items[current];
        if (item !== undefined) await task(item, current);
      }
    }),
  );
}

function download(item: SnapshotManifestItem): Promise<PreparedSnapshot> {
  const key = identityKey(item.instrument_id, item.interval) + '\u0000' + (item.snapshot_id ?? item.fingerprint);
  const pending = downloadInFlight.get(key);
  if (pending) return pending;
  let request: Promise<PreparedSnapshot>;
  request = apiRequest<PreparedSnapshot>(
    `/api/analytics/precomputed/${encodeURIComponent(item.instrument_id)}/${encodeURIComponent(item.interval)}`,
    { timeoutMs: 90_000 },
    )
    .then((payload) => {
      if ((item.snapshot_id && payload.snapshot_id !== item.snapshot_id)
        || payload.fingerprint !== item.fingerprint
        || payload.interval !== item.interval
        || payload.provenance?.instrument_id !== item.instrument_id) {
        throw new Error('Manifest/snapshot fingerprint mismatch');
      }
      if (!isCompleteSnapshot(payload)) {
        throw new Error('The server returned an incomplete analytics snapshot');
      }
      return payload;
    })
    .finally(() => {
      if (downloadInFlight.get(key) === request) downloadInFlight.delete(key);
    });
  downloadInFlight.set(key, request);
  return request;
}

async function synchronize(force: boolean): Promise<void> {
  const currentGeneration = generation;
  setProgress({ phase: 'manifest', total: 0, completed: 0, errors: [], startedAt: Date.now() });
  try {
    const [watchlist, manifest] = await Promise.all([
      // Share the application-scoped watchlist cache (and its in-flight
      // request) instead of issuing a second `/api/watchlist` call.
      portfolioService.getWatchlist(),
      apiRequest<ManifestResponse>('/api/analytics/precomputed/index'),
    ]);
    if (currentGeneration !== generation) return;
    snapshotStore.setManifest(manifest.items ?? []);
    const watched = new Set(
      (watchlist.items ?? [])
        .map((item) => item.instrument_id)
        .filter((id): id is string => Boolean(id)),
    );
    // The workspace loads the selected timeframe on demand. Warm a bounded
    // number of daily bundles instead of downloading every timeframe at startup.
    const items = (manifest.items ?? [])
      .filter((item) => item.interval === '1d' && watched.has(item.instrument_id))
      .slice(0, 4);
    const errors: string[] = [];
    let completed = 0;
    const pending: SnapshotManifestItem[] = [];

    for (const item of items) {
      if (item.status !== 'READY' || !item.fingerprint) {
        completed += 1;
        continue;
      }
      pending.push(item);
    }

    const checked = await Promise.all(pending.map(async (item) => {
      const expected = await readDataset(item.instrument_id, item.interval).catch((error: unknown) => error);
      const cached = snapshotStore.getSnapshot(item.instrument_id, item.interval);
      return { item, expected, reuse: !force && cached && isDatasetIdentity(expected)
        && sameDataset(cached.provenance, expected)
        && (cached.snapshot_id ?? cached.fingerprint) === (item.snapshot_id ?? item.fingerprint) };
    }));
    if (currentGeneration !== generation) return;
    const work = checked.filter(({ reuse }) => !reuse);
    completed += checked.length - work.length;

    setProgress({
      phase: 'hydrating',
      total: items.length,
      completed,
      errors,
      startedAt: progress.startedAt,
    });

    // One batched read for every entry that actually needs checking.
    let locals: Array<Awaited<ReturnType<typeof snapshotDatabase.get>>> = [];
    if (work.length > 0) {
      try {
        locals = await snapshotDatabase.getMany(
          work.map(({ item }) => [item.instrument_id, item.interval] as const),
        );
      } catch (error) {
        errors.push(`local snapshot read: ${error instanceof Error ? error.message : String(error)}`);
      }
    }

    await runPool(work, 2, async ({ item, expected }, index) => {
      try {
        if (currentGeneration !== generation) return;
        if (!isDatasetIdentity(expected)) throw expected;
        const local = locals[index];
        if (
          local
          && (!item.snapshot_id || local.payload.snapshot_id === item.snapshot_id)
          && local.fingerprint === item.fingerprint
          && local.schemaVersion === ANALYTICS_SCHEMA_VERSION
          && isCompleteSnapshot(local.payload)
          && sameDataset(local.payload.provenance, expected)
          && local.payload.fingerprint === item.fingerprint
          && local.payload.interval === item.interval
          && local.payload.provenance?.instrument_id === item.instrument_id
        ) {
          snapshotStore.setSnapshot(item.instrument_id, item.interval, local.payload);
          return;
        }
        if (item.status === 'READY' && item.fingerprint) {
          const payload = await download(item);
          if (!sameDataset(payload.provenance, expected)) return;
          const bundle = {
            instrumentId: item.instrument_id,
            interval: item.interval,
            fingerprint: item.fingerprint,
            schemaVersion: Number(payload.schema_version ?? 1),
            syncedAt: new Date().toISOString(),
            payload,
          };
          if (currentGeneration !== generation) return;
          snapshotStore.setSnapshot(item.instrument_id, item.interval, payload);
          await snapshotDatabase.put(bundle);
        }
      } catch (error) {
        errors.push(
          `${item.instrument_id} ${item.interval}: ${error instanceof Error ? error.message : String(error)}`,
        );
      } finally {
        completed += 1;
        if (currentGeneration === generation) {
          setProgress({
            phase: 'hydrating',
            total: items.length,
            completed,
            errors: [...errors],
            startedAt: progress.startedAt,
          });
        }
      }
    });

    if (currentGeneration !== generation) return;
    lastSyncAt = Date.now();
    setProgress({
      phase: errors.length ? 'error' : 'ready',
      total: items.length,
      completed,
      errors,
      startedAt: progress.startedAt,
      durationMs: Date.now() - (progress.startedAt ?? Date.now()),
    });
  } catch (error) {
    if (currentGeneration !== generation) return;
    lastSyncAt = Date.now();
    setProgress({
      ...progress,
      phase: 'error',
      errors: [error instanceof Error ? error.message : String(error)],
    });
  }
}

function synchronizeOnce(force = false): Promise<void> {
  if (syncing) return syncing;
  const request = synchronize(force).finally(() => {
    if (syncing === request) syncing = undefined;
  });
  syncing = request;
  return request;
}

function onVisibilityChange(): void {
  if (document.visibilityState === 'visible' && Date.now() - lastSyncAt >= 30_000) {
    void synchronizeOnce();
  }
}

export const snapshotHydrator = {
  start(): Promise<void> {
    if (!started) {
      if (!visibilityBound && typeof document !== 'undefined') {
        document.addEventListener('visibilitychange', onVisibilityChange);
        visibilityBound = true;
      }
      started = synchronizeOnce();
      // Manifest polling is application-scoped, not tied to Analytics
      // navigation. Hidden tabs pause polling and catch up when visible.
      refreshTimer = setInterval(() => {
        if (typeof document === 'undefined' || document.visibilityState !== 'hidden') {
          void synchronizeOnce();
        }
      }, 60_000);
    }
    return started;
  },
  /**
   * Reconcile the manifest. Manual refresh forces every ready entry to be
   * rechecked; passing `false` keeps the per-entry fingerprint short-circuit.
   */
  refresh(force = true): Promise<void> {
    started = synchronizeOnce(force);
    return started;
  },
  getProgress(): Progress {
    return progress;
  },
  subscribe(listener: () => void): () => void {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
  stop(): void {
    if (refreshTimer !== undefined) clearInterval(refreshTimer);
    refreshTimer = undefined;
    if (visibilityBound && typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', onVisibilityChange);
      visibilityBound = false;
    }
    generation += 1;
    started = undefined;
    syncing = undefined;
    lastSyncAt = 0;
    downloadInFlight.clear();
  },
};
