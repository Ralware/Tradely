import { apiRequest } from './api';
import { cacheEvent } from './cacheDiagnostics';
import type {
  Instrument,
  InstrumentResolutionResponse,
  InstrumentSearchResponse,
} from '../types/api';

const SHORT_TIMEOUT = 15_000;
const INSTRUMENT_TTL = 24 * 60 * 60_000;
const RESOLUTION_TTL = 5 * 60_000;

interface TimedEntry<T> {
  data: T;
  fetchedAt: number;
}

const instrumentCache = new Map<string, TimedEntry<Instrument>>();
const instrumentInFlight = new Map<string, Pending<Instrument>>();
const resolutionCache = new Map<string, TimedEntry<InstrumentResolutionResponse>>();
const resolutionInFlight = new Map<string, Pending<InstrumentResolutionResponse>>();

interface Pending<T> {
  controller: AbortController;
  promise: Promise<T>;
  consumers: number;
}

function subscribe<T>(pending: Pending<T>, signal?: AbortSignal): Promise<T> {
  pending.consumers++;
  return new Promise((resolve, reject) => {
    let active = true;
    function release() {
      if (!active) return false;
      active = false;
      signal?.removeEventListener('abort', abort);
      pending.consumers--;
      return true;
    }
    function abort() {
      if (!release()) return;
      if (!pending.consumers) pending.controller.abort();
      reject(new DOMException('Instrument request aborted', 'AbortError'));
    }
    signal?.addEventListener('abort', abort, { once: true });
    pending.promise.then(
      value => { if (release()) resolve(value); },
      error => { if (release()) reject(error); },
    );
    if (signal?.aborted) abort();
  });
}

function cacheEventFor(kind: string, key: string, event: 'hit' | 'request' | 'dedupe' | 'store') {
  cacheEvent(event, { kind, key });
}

const searches = new Map<string, TimedEntry<InstrumentSearchResponse>>();
const searching = new Map<string, Pending<InstrumentSearchResponse>>();

function fresh<T>(cache: Map<string, TimedEntry<T>>, key: string, ttl: number) {
  const entry = cache.get(key);
  if (!entry) return;
  const age = Date.now() - entry.fetchedAt;
  if (age >= 0 && age < ttl) return entry.data;
  cache.delete(key);
}

function lookup<T>(
  kind: string, key: string, path: string, query: Record<string, string | number>,
  cache: Map<string, TimedEntry<T>>, requests: Map<string, Pending<T>>,
  ttl: number, signal?: AbortSignal,
): Promise<T> {
  if (signal?.aborted) return Promise.reject(new DOMException('Instrument request aborted', 'AbortError'));
  const cached = fresh(cache, key, ttl);
  if (cached !== undefined) {
    cacheEventFor(kind, key, 'hit');
    return Promise.resolve(cached);
  }
  const pending = requests.get(key);
  if (pending && !pending.controller.signal.aborted) {
    cacheEventFor(kind, key, 'dedupe');
    return subscribe(pending, signal);
  }
  cacheEventFor(kind, key, 'request');
  const controller = new AbortController();
  const promise = apiRequest<T>(path, { query, signal: controller.signal, timeoutMs: SHORT_TIMEOUT })
    .then(data => {
      if (requests.get(key) === request && !controller.signal.aborted) {
        cache.delete(key);
        if (cache.size >= 128) cache.delete(cache.keys().next().value!);
        cache.set(key, { data, fetchedAt: Date.now() });
        cacheEventFor(kind, key, 'store');
      }
      return data;
    }).finally(() => {
      if (requests.get(key) === request) requests.delete(key);
    });
  const request = { controller, promise, consumers: 0 };
  requests.set(key, request);
  return subscribe(request, signal);
}

export const instrumentService = {
  search(query: string, signal?: AbortSignal, options: { limit?: number } = {}) {
    const limit = options.limit ?? 20;
    const q = query.trim();
    return lookup('instrument-search', JSON.stringify([q, limit]), '/api/instruments/search',
      { q, limit }, searches, searching, 30_000, signal);
  },

  resolve(query: string, signal?: AbortSignal) {
    return lookup('instrument-resolution', query.trim().toLowerCase(), '/api/instruments/resolve',
      { query }, resolutionCache, resolutionInFlight, RESOLUTION_TTL, signal);
  },

  get(instrumentId: string, signal?: AbortSignal) {
    return lookup('instrument', instrumentId, '/api/instruments/' + encodeURIComponent(instrumentId),
      {}, instrumentCache, instrumentInFlight, INSTRUMENT_TTL, signal);
  },

  getCached(instrumentId: string): Instrument | null {
    return fresh(instrumentCache, instrumentId, INSTRUMENT_TTL) ?? null;
  },

  invalidate(instrumentId?: string): void {
    // Search and resolution results can both contain the changed listing.
    searches.clear();
    searching.clear();
    resolutionCache.clear();
    resolutionInFlight.clear();
    if (instrumentId) {
      instrumentCache.delete(instrumentId);
      instrumentInFlight.delete(instrumentId);
    } else {
      instrumentCache.clear();
      instrumentInFlight.clear();
    }
    cacheEvent('invalidate', { kind: 'instrument' });
  },
};
