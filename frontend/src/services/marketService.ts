import { apiRequest } from './api';
import { canonicalInterval } from '../utils/timeframes';
import { analyticsMemory, estimateAnalyticsBytes } from './analyticsMemory';
import { cacheEvent } from './cacheDiagnostics';
import { isDatasetIdentity, readDataset, sameDataset, samePolicy, samePriceBasis } from './datasetIdentity';
import type {
  CandlesResponse,
  Market,
} from '../types/api';

export interface CandleQuery {
  instrumentId?: string | null;
  symbol?: string;
  market?: Market;
  exchange?: string | null;
  interval?: string;
  days?: number;
  endAt?: string;
  provider?: string;
  adjustmentMode?: string;
  refreshLatest?: boolean;
}

const LONG_TIMEOUT = 120_000;

export interface CandleRequestOptions {
  force?: boolean;
  incremental?: boolean;
  refreshLatest?: boolean;
  /** Per-request override; the one-second poll uses a short bound. */
  timeoutMs?: number;
}

function abortError(): DOMException {
  return new DOMException('The operation was aborted.', 'AbortError');
}

interface CandleRequest {
  promise: Promise<CandlesResponse>;
  controller: AbortController;
  consumers: number;
}

function subscribe(request: CandleRequest, signal?: AbortSignal): Promise<CandlesResponse> {
  request.consumers += 1;
  return new Promise<CandlesResponse>((resolve, reject) => {
    let active = true;
    function release() {
      if (!active) return false;
      active = false;
      request.consumers -= 1;
      signal?.removeEventListener('abort', onAbort);
      return true;
    }
    function onAbort(): void {
      if (!release()) return;
      if (request.consumers === 0) request.controller.abort();
      reject(abortError());
    }
    signal?.addEventListener('abort', onAbort, { once: true });
    request.promise.then(
      (value) => { if (release()) resolve(value); },
      (error) => { if (release()) reject(error); },
    );
    if (signal?.aborted) onAbort();
  });
}

interface CandleCacheEntry {
  data: CandlesResponse;
  fetchedAt: number;
}

const candleCache = new Map<string, CandleCacheEntry>();
const candleInFlight = new Map<string, CandleRequest>();
const budgetKey = (key: string) => 'candles:' + key;

function candleKey(query: CandleQuery): string {
  return JSON.stringify([
    query.instrumentId ?? query.symbol ?? '',
    query.market ?? '',
    query.exchange ?? '',
    canonicalInterval(query.interval ?? '1d'),
    query.days ?? 365,
    query.provider ?? 'auto',
    query.adjustmentMode ?? 'default',
    query.endAt ?? '',
  ]);
}

function candleTtl(interval: string): number {
  switch (interval) {
    case '1m':
      return 30_000;
    case '3m':
    case '5m':
      return 60_000;
    case '15m':
    case '30m':
    case '45m':
      return 2 * 60_000;
    case '1h':
    case '2h':
    case '4h':
    case '6h':
    case '8h':
    case '12h':
      return 5 * 60_000;
    case '1d':
    case '3d':
      return 15 * 60_000;
    case '1wk':
    case '1w':
      return 60 * 60_000;
    case '1mo':
    case '1M':
      return 6 * 60 * 60_000;
    default:
      return 5 * 60_000;
  }
}

function normalizeQuery(query: CandleQuery) {
  return {
    instrument_id: query.instrumentId ?? undefined,
    symbol: query.symbol ?? undefined,
    market: query.market ?? undefined,
    exchange: query.exchange ?? undefined,
    interval: canonicalInterval(query.interval ?? '1d'),
    days: query.days ?? 365,
    end_at: query.endAt,
    provider: query.provider ?? 'auto',
    adjustment_mode: query.adjustmentMode,
    refresh_latest: query.refreshLatest ?? false,
  };
}

// A revision delta is only useful for the same listing, window and price basis.
// Check the reconstructed window before making it visible to any consumer.
export function mergeRevision(base: CandlesResponse, update: CandlesResponse): CandlesResponse | undefined {
  const a = base.dataset_identity, b = update.dataset_identity, range = update.verified_available;
  if (!isDatasetIdentity(a) || !isDatasetIdentity(b) || !samePolicy(a, b) || !samePriceBasis(a, b) ||
    a.dataset_revision !== update.delta_from || b.dataset_revision < a.dataset_revision || !range ||
    base.instrument?.instrument_id !== update.instrument?.instrument_id || base.interval !== update.interval) return;
  const first = Date.parse(range.first), last = Date.parse(range.last);
  let candles = base.candles;
  if (update.candles.length || base.count !== update.count) {
    const rows = new Map(base.candles.map(row => [Date.parse(row.timestamp), row]));
    for (const row of update.candles) rows.set(Date.parse(row.timestamp), row);
    candles = [...rows].filter(([t]) => t >= first && t <= last).sort(([x], [y]) => x - y).map(([, row]) => row);
  }
  if (!candles.length || candles.length !== update.count || candles.length !== range.count ||
    Date.parse(candles[0].timestamp) !== first || Date.parse(candles.at(-1)!.timestamp) !== last) return;
  return { ...update, delta_from: undefined, candles };
}

export const marketService = {
  recentCandles(query: CandleQuery, maxAge: number) {
    const key = candleKey(query), entry = candleCache.get(key);
    if (!entry || Date.now() - entry.fetchedAt >= maxAge) return;
    analyticsMemory.touch(budgetKey(key));
    return entry.data;
  },

  getCachedCandles(query: CandleQuery): CandlesResponse | undefined {
    const key = candleKey(query);
    const entry = candleCache.get(key);
    if (entry) analyticsMemory.touch(budgetKey(key));
    return entry?.data;
  },

  /**
   * Historical candles are cached by instrument + interval + history window.
   * The cache is application-scoped, so opening the same instrument again (or
   * the watchlist sparkline for it) does not re-request historical data.
   */
  getCandles(
    query: CandleQuery,
    signal?: AbortSignal,
    options: CandleRequestOptions = {},
  ): Promise<CandlesResponse> {
    if (signal?.aborted) {
      return Promise.reject(abortError());
    }
    const requestQuery = { ...query, refreshLatest: options.refreshLatest ?? query.refreshLatest };
    const key = candleKey(requestQuery);
    const interval = requestQuery.interval ?? '1d';
    const cached = candleCache.get(key);
    if (!options.force && !requestQuery.refreshLatest && cached && Date.now() - cached.fetchedAt < candleTtl(interval)) {
      const instrumentId = requestQuery.instrumentId ?? cached.data.instrument?.instrument_id;
      if (instrumentId && isDatasetIdentity(cached.data.dataset_identity)) {
        return readDataset(instrumentId, canonicalInterval(interval), requestQuery.adjustmentMode).then((identity) => {
          if (signal?.aborted) throw abortError();
          if (!sameDataset(cached.data.dataset_identity, identity)) {
            return this.getCandles(query, signal, { ...options, force: true });
          }
          analyticsMemory.touch(budgetKey(key));
          cacheEvent('hit', { kind: 'candles', key });
          return cached.data;
        });
      }
    }
    const refreshKey = key + ':latest';
    const requestKey = requestQuery.refreshLatest ? refreshKey : key;
    const pending = candleInFlight.get(refreshKey) ?? candleInFlight.get(requestKey);
    if (pending && !pending.controller.signal.aborted) {
      cacheEvent('dedupe', { kind: 'candles', key });
      return subscribe(pending, signal);
    }

    cacheEvent('request', { kind: 'candles', key, force: Boolean(options.force) });
    const controller = new AbortController();
    const load = (revision?: number) => apiRequest<CandlesResponse>('/api/market/candles', {
      query: { ...normalizeQuery(requestQuery), since_revision: revision },
      timeoutMs: options.timeoutMs ?? LONG_TIMEOUT,
      signal: controller.signal,
    });
    const revision = options.incremental && !requestQuery.endAt ? cached?.data.dataset_identity?.dataset_revision : undefined;
    const promise = load(revision).then(async response => {
      const data = response.delta_from == null ? response : (cached && mergeRevision(cached.data, response)) ?? await load();
      if (!controller.signal.aborted && candleInFlight.get(requestKey) === request) {
        const current = candleCache.get(key);
        const identity = data.dataset_identity;
        const prior = current?.data.dataset_identity;
        if (!isDatasetIdentity(identity) || identity.price_basis_status === 'pending') return data;
        if (current && isDatasetIdentity(prior) && samePolicy(identity, prior)
          && identity.dataset_revision < prior.dataset_revision) return current.data;
        if (!analyticsMemory.reserve(budgetKey(key), {
          bytes: estimateAnalyticsBytes(data) + 64,
          evict: () => { candleCache.delete(key); },
        })) return data;
        candleCache.set(key, { data, fetchedAt: Date.now() });
        cacheEvent('store', { kind: 'candles', key });
      }
      return data;
    }).finally(() => {
      if (candleInFlight.get(requestKey) === request) candleInFlight.delete(requestKey);
    });
    const request = { promise, controller, consumers: 0 };
    candleInFlight.set(requestKey, request);
    return subscribe(request, signal);
  },

  invalidateCandles(query?: CandleQuery): void {
    if (query) {
      const key = candleKey(query);
      analyticsMemory.remove(budgetKey(key));
      candleCache.delete(key);
      candleInFlight.get(key)?.controller.abort();
      candleInFlight.delete(key);
      candleInFlight.get(key + ':latest')?.controller.abort();
      candleInFlight.delete(key + ':latest');
      return;
    }
    for (const key of candleCache.keys()) analyticsMemory.remove(budgetKey(key));
    for (const pending of candleInFlight.values()) pending.controller.abort();
    candleCache.clear();
    candleInFlight.clear();
    cacheEvent('invalidate', { kind: 'candles' });
  },

};
