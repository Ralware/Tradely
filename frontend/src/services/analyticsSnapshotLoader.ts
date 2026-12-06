import { apiRequest } from './api';
import { cacheEvent } from './cacheDiagnostics';
import { snapshotDatabase } from './snapshotDatabase';
import { snapshotStore } from './snapshotStore';
import type { PreparedSnapshot } from './snapshotStore';
import { isTimestampFresh } from '../utils/freshness';
import { ANALYTICS_SCHEMA_VERSION, isDatasetIdentity, readDataset, sameDataset, samePolicy, type DatasetIdentity } from './datasetIdentity';
import { isDefaultInterval } from '../utils/timeframes';

export { ANALYTICS_SCHEMA_VERSION } from './datasetIdentity';

export function isCompleteSnapshot(value: PreparedSnapshot | undefined): value is PreparedSnapshot {
  if (!value || value.schema_version !== ANALYTICS_SCHEMA_VERSION || !value.fingerprint) return false;
  if (!isDatasetIdentity(value.provenance) || value.provenance.price_basis_status === 'pending') return false;
  const candles = value.analysis?.candles;
  const series = value.indicator_series?.series;
  return Array.isArray(candles) && candles.length > 0
    && Array.isArray(series) && series.length === candles.length
    && Boolean(value.technical_ratings?.summary)
    && value.indicator_series?.fingerprint === value.fingerprint
    && value.provenance?.ohlcv_fingerprint === value.fingerprint
    && value.analysis?.fingerprint === value.fingerprint
    && value.technical_ratings?.fingerprint === value.fingerprint;
}

export interface SnapshotLoadDependencies {
  readIdentity?: typeof readDataset;
  readLocal: (instrumentId: string, interval: string) => Promise<PreparedSnapshot | undefined>;
  writeLocal: (instrumentId: string, interval: string, snapshot: PreparedSnapshot) => Promise<void>;
  request: (instrumentId: string, interval: string, signal?: AbortSignal, refreshLatest?: boolean) => Promise<PreparedSnapshot>;
}

const defaultDependencies: SnapshotLoadDependencies = {
  readIdentity: readDataset,
  async readLocal(instrumentId, interval) {
    const memory = snapshotStore.getSnapshot(instrumentId, interval);
    if (isCompleteSnapshot(memory)) return memory;
    return (await snapshotDatabase.get(instrumentId, interval))?.payload;
  },
  async writeLocal(instrumentId, interval, payload) {
    await snapshotDatabase.put({
      instrumentId,
      interval,
      fingerprint: payload.fingerprint,
      schemaVersion: Number(payload.schema_version),
      syncedAt: new Date().toISOString(),
      payload,
    });
  },
  request(instrumentId, interval, signal, refreshLatest) {
    return apiRequest<PreparedSnapshot>(
      `/api/analytics/on-demand/${encodeURIComponent(instrumentId)}/${encodeURIComponent(interval)}`,
      { query: refreshLatest ? { refresh_latest: true } : undefined, signal, timeoutMs: 120_000 },
    );
  },
};

export function isSnapshotFresh(
  snapshot: PreparedSnapshot,
  now: Date = new Date(),
): boolean {
  if (!snapshot || snapshot.analysis?.is_stale === true || snapshot.technical_ratings?.is_stale === true) return false;
  if (snapshot.provenance?.data_freshness === 'stale') return false;
  const interval = String(snapshot.interval ?? snapshot.analysis?.interval ?? '1d');
  const market = String(snapshot.analysis?.market ?? snapshot.market ?? '');
  // The candle timestamp is authoritative; a snapshot generated hours ago for
  // an intraday timeframe must not be reused just because its flags said fresh.
  const latest =
    snapshot.provenance?.latest_candle_timestamp
    ?? snapshot.analysis?.as_of
    ?? snapshot.generated_at;
  return isTimestampFresh(latest, market, interval, now);
}

/**
 * How long a successful validation is trusted for navigation purposes. If the
 * user leaves Analytics and returns inside this window, the complete local
 * snapshot is served without another on-demand calculation. The window is
 * deliberately short for intraday data and longer for daily/weekly bars.
 */
function revalidateAfterMs(interval: string): number {
  switch (interval) {
    case '1m': return 15_000;
    case '3m': return 20_000;
    case '5m': return 30_000;
    case '15m':
    case '30m':
    case '45m': return 60_000;
    case '1h':
    case '2h':
    case '4h':
    case '6h':
    case '8h':
    case '12h': return 5 * 60_000;
    case '1d':
    case '3d': return 15 * 60_000;
    case '1wk':
    case '1w': return 60 * 60_000;
    case '1mo':
    case '1M': return 6 * 60 * 60_000;
    default: return 5 * 60_000;
  }
}

function snapshotKey(instrumentId: string, interval: string): string {
  return `${instrumentId}\u0000${interval}`;
}

const lastValidated = new Map<string, number>();
const verifiedIdentities = new Map<string, { identity: DatasetIdentity; at: number }>();
const inFlight = new Map<string, Promise<PreparedSnapshot>>();
const identityMaxAge = 12_000;

export function observeSnapshotDataset(instrumentId: string, interval: string, identity: DatasetIdentity): void {
  const key = snapshotKey(instrumentId, interval);
  verifiedIdentities.delete(key);
  verifiedIdentities.set(key, { identity, at: Date.now() });
  if (verifiedIdentities.size > 160) {
    const oldest = verifiedIdentities.keys().next().value;
    if (oldest !== undefined) verifiedIdentities.delete(oldest);
  }
}

function markValidated(key: string): void {
  lastValidated.delete(key);
  lastValidated.set(key, Date.now());
  if (lastValidated.size > 160) {
    const oldest = lastValidated.keys().next().value;
    if (oldest !== undefined) lastValidated.delete(oldest);
  }
}

export interface LoadAnalyticsSnapshotOptions {
  signal?: AbortSignal;
  onCached?: (snapshot: PreparedSnapshot) => void;
  dependencies?: SnapshotLoadDependencies;
  /** Bypass the local snapshot and the navigation validation window. */
  forceRefresh?: boolean;
  /** Keep the local snapshot visible, then ask the backend to refresh the latest candle tail. */
  refreshLatest?: boolean;
  /**
   * Serve a complete local snapshot without revalidating when it was already
   * validated recently. The Analytics workspace enables this; loader tests and
   * callers that need strict freshness leave it off.
   */
  reuseRecentlyValidated?: boolean;
}

export async function loadAnalyticsSnapshot(
  instrumentId: string,
  interval: string,
  options: LoadAnalyticsSnapshotOptions = {},
): Promise<PreparedSnapshot> {
  const dependencies = options.dependencies ?? defaultDependencies;
  const key = snapshotKey(instrumentId, interval);
  if (options.signal?.aborted) throw new DOMException('The operation was aborted.', 'AbortError');
  const observed = !options.dependencies ? verifiedIdentities.get(key) : undefined;
  const recent = !options.forceRefresh && !options.refreshLatest && options.reuseRecentlyValidated
    && observed && Date.now() - observed.at < identityMaxAge ? observed.identity : undefined;
  const readIdentity = recent ?? dependencies.readIdentity?.(instrumentId, interval).then((identity) => {
    if (!options.dependencies && verifiedIdentities.get(key) === observed) observeSnapshotDataset(instrumentId, interval, identity);
    return identity;
  });

  const [local, expected] = await Promise.all([
    dependencies.readLocal(instrumentId, interval).catch((error: unknown) => {
      console.warn('[CACHE] browser snapshot read failed; continuing to backend', error);
      return undefined;
    }),
    readIdentity,
  ]);
  // A live observation received during a metadata or disk read takes precedence.
  const currentExpected = (!options.dependencies ? verifiedIdentities.get(key)?.identity : undefined) ?? expected;

  if (
    isCompleteSnapshot(local)
    && local.interval === interval
    && local.provenance?.instrument_id === instrumentId
    && (!currentExpected || sameDataset(local.provenance, currentExpected))
  ) {
    if (!options.signal?.aborted) options.onCached?.(local);
    if (!options.forceRefresh) {
      if (isSnapshotFresh(local) && !options.refreshLatest) {
        markValidated(key);
        cacheEvent('hit', { kind: 'snapshot', key, fresh: true });
        return local;
      }
      const validatedAt = lastValidated.get(key) ?? 0;
      if (
        !options.refreshLatest
        && options.reuseRecentlyValidated
        && Date.now() - validatedAt < revalidateAfterMs(interval)
      ) {
        cacheEvent('hit', { kind: 'snapshot', key, fresh: false, recentlyValidated: true });
        return local;
      }
    }
  }

  if (options.signal?.aborted) {
    const pending = inFlight.get(`${key}${options.refreshLatest ? '\u0000latest' : options.forceRefresh ? '\u0000force' : ''}`);
    if (!pending) {
      cacheEvent('cancel', { kind: 'snapshot', key });
      throw new DOMException('The operation was aborted.', 'AbortError');
    }
  }

  // Optional cold requests have a single chart consumer. Abort obsolete ones
  // rather than leaving a queue of provider loads behind rapid navigation.
  const optionalSignal = !options.dependencies && !isDefaultInterval(interval) ? options.signal : undefined;
  const requestKey = `${key}${options.refreshLatest ? '\u0000latest' : options.forceRefresh ? '\u0000force' : ''}`;
  if (optionalSignal?.aborted) throw new DOMException('The operation was aborted.', 'AbortError');
  let pending = inFlight.get(requestKey);
  if (pending) {
    cacheEvent('dedupe', { kind: 'snapshot', key });
  } else {
    cacheEvent('request', { kind: 'snapshot', key, force: Boolean(options.forceRefresh) });
    // The network request deliberately does not receive the caller's abort
    // signal: a component unmount must not discard a response that other
    // consumers (or the next navigation) can reuse from the shared cache.
    let request: Promise<PreparedSnapshot>;
    request = (options.refreshLatest
      ? dependencies.request(instrumentId, interval, optionalSignal, true)
      : dependencies.request(instrumentId, interval, optionalSignal))
      .then(async (remote) => {
        if (!isCompleteSnapshot(remote) || remote.interval !== interval
          || remote.provenance?.instrument_id !== instrumentId) {
          throw new Error('The server returned an incomplete or mismatched analytics snapshot.');
        }
        const latest = (!options.dependencies ? verifiedIdentities.get(key)?.identity : undefined) ?? currentExpected;
        if (latest && (!samePolicy(remote.provenance, latest)
          || remote.provenance.dataset_revision < latest.dataset_revision
          || remote.provenance.action_basis_revision < latest.action_basis_revision)) {
          throw new Error('The server returned an outdated or incompatible analytics dataset.');
        }
        if (!options.dependencies) observeSnapshotDataset(instrumentId, interval, remote.provenance);
        try {
          await dependencies.writeLocal(instrumentId, interval, remote);
        } catch (error) {
          // The on-demand API has already published the validated bundle to local SQLite.
          console.warn('[CACHE] browser snapshot write failed; keeping validated backend result', error);
        }
        markValidated(key);
        cacheEvent('store', { kind: 'snapshot', key });
        return remote;
      })
      .finally(() => {
        if (inFlight.get(requestKey) === request) inFlight.delete(requestKey);
      });
    inFlight.set(requestKey, request);
    optionalSignal?.addEventListener('abort', () => {
      if (inFlight.get(requestKey) === request) inFlight.delete(requestKey);
    }, { once: true });
    pending = request;
  }

  return pending;
}

export function invalidateSnapshotValidation(instrumentId: string, interval: string): void {
  lastValidated.delete(snapshotKey(instrumentId, interval));
  verifiedIdentities.delete(snapshotKey(instrumentId, interval));
  cacheEvent('invalidate', { kind: 'snapshot', key: snapshotKey(instrumentId, interval) });
}
