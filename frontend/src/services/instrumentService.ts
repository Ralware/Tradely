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

export const instrumentService = {
  /** Unified recognition: exact symbols, names, aliases and crypto pairs. */
  search(
    query: string,
    signal?: AbortSignal,
    options: { limit?: number } = {},
  ): Promise<InstrumentSearchResponse> {
    return apiRequest<InstrumentSearchResponse>('/api/instruments/search', {
      query: { q: query, limit: options.limit ?? 20 },
      signal,
      timeoutMs: SHORT_TIMEOUT,
    });
  },

  resolve(query: string, signal?: AbortSignal): Promise<InstrumentResolutionResponse> {
    const key = query.trim().toLowerCase();
    const cached = resolutionCache.get(key);
    if (cached && Date.now() - cached.fetchedAt < RESOLUTION_TTL) {
      cacheEventFor('instrument-resolution', key, 'hit');
      return Promise.resolve(cached.data);
    }
    const pending = resolutionInFlight.get(key);
    if (pending && !pending.controller.signal.aborted) {
      cacheEventFor('instrument-resolution', key, 'dedupe');
      return subscribe(pending, signal);
    }
    cacheEventFor('instrument-resolution', key, 'request');
    const controller = new AbortController();
    const promise = apiRequest<InstrumentResolutionResponse>('/api/instruments/resolve', {
      query: { query },
      signal: controller.signal,
      timeoutMs: SHORT_TIMEOUT,
    }).then((response) => {
      resolutionCache.set(key, { data: response, fetchedAt: Date.now() });
      cacheEventFor('instrument-resolution', key, 'store');
      return response;
    }).finally(() => {
      if (resolutionInFlight.get(key) === request) resolutionInFlight.delete(key);
    });
    const request = { controller, promise, consumers: 0 };
    resolutionInFlight.set(key, request);
    return subscribe(request, signal);
  },

  get(instrumentId: string, signal?: AbortSignal): Promise<Instrument> {
    const cached = instrumentCache.get(instrumentId);
    if (cached && Date.now() - cached.fetchedAt < INSTRUMENT_TTL) {
      cacheEventFor('instrument', instrumentId, 'hit');
      return Promise.resolve(cached.data);
    }
    const pending = instrumentInFlight.get(instrumentId);
    if (pending && !pending.controller.signal.aborted) {
      cacheEventFor('instrument', instrumentId, 'dedupe');
      return subscribe(pending, signal);
    }
    cacheEventFor('instrument', instrumentId, 'request');
    const controller = new AbortController();
    const promise = apiRequest<Instrument>(
      `/api/instruments/${encodeURIComponent(instrumentId)}`,
      { timeoutMs: SHORT_TIMEOUT, signal: controller.signal },
    ).then((instrument) => {
      instrumentCache.set(instrumentId, { data: instrument, fetchedAt: Date.now() });
      cacheEventFor('instrument', instrumentId, 'store');
      return instrument;
    }).finally(() => {
      if (instrumentInFlight.get(instrumentId) === request) instrumentInFlight.delete(instrumentId);
    });
    const request = { controller, promise, consumers: 0 };
    instrumentInFlight.set(instrumentId, request);
    return subscribe(request, signal);
  },

  getCached(instrumentId: string): Instrument | null {
    return instrumentCache.get(instrumentId)?.data ?? null;
  },

  invalidate(instrumentId?: string): void {
    if (instrumentId) {
      instrumentCache.delete(instrumentId);
      return;
    }
    instrumentCache.clear();
    instrumentInFlight.clear();
    resolutionCache.clear();
    resolutionInFlight.clear();
    cacheEvent('invalidate', { kind: 'instrument' });
  },
};
