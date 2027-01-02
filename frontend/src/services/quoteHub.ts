import { validateFinancialResponse, validateQuote } from './financialResponse';
import { buildApiUrl } from './api';
import type { Market, Quote } from '../types/api';

export interface QuoteRef {
  instrument_id: string;
  symbol: string;
  market: Market;
  exchange: string;
  currency?: string;
  activePortfolio?: boolean;
}

type Listener = () => void;

const STREAM_PATH = '/api/market/quotes/stream';
const QUOTES_PATH = '/api/market/quotes';
const FALLBACK_POLL_MS = 30_000;
const REFRESH_DEBOUNCE_MS = 120;
// A quote fetched this recently is still authoritative enough to render while
// the stream reconnects, so remounting a view must not trigger another batch.
const REUSE_QUOTE_MS = 15_000;

function timestamp(value: string | null | undefined): number {
  if (!value) {
    return 0;
  }
  const parsed = Date.parse(value);
  return Number.isNaN(parsed) ? 0 : parsed;
}

function isNewer(candidate: Quote, current: Quote): boolean {
  const candidateTime = timestamp(candidate.quote_time);
  const currentTime = timestamp(current.quote_time);
  if (candidateTime !== currentTime) {
    return candidateTime > currentTime;
  }
  return timestamp(candidate.retrieved_at) > timestamp(current.retrieved_at);
}

/**
 * Decides whether a quote may replace the cached value. A provider response
 * with an older timestamp can never overwrite a newer price, and an unavailable
 * response without a price never erases the last valid valuation.
 */
export function resolveQuoteUpdate(current: Quote | undefined, candidate: Quote): Quote | null {
  if (!candidate?.instrument_id) {
    return null;
  }
  if (!current) {
    return candidate;
  }
  if (candidate.instrument_id !== current.instrument_id || (candidate.price === null && current.price !== null)) return null;
  if (!isNewer(candidate, current)) return null;
  if (timestamp(candidate.quote_time) === timestamp(current.quote_time) && candidate.price !== current.price) return null;
  return candidate;
}

/**
 * One app-wide quote cache shared by the watchlist, portfolio and analysis
 * surfaces. It keeps a single REST batch and a single SSE subscription per
 * instrument set, so the same provider response is never requested twice for
 * the same visual state.
 */
class QuoteHub {
  private entries = new Map<string, { ref: QuoteRef; count: number; liveCount: number }>();
  private quotes = new Map<string, Quote>();
  private listeners = new Set<Listener>();
  // An unavailable response can leave the last valuation in the cache. Track
  // its presentation status separately and recover on a valid observation.
  private issues = new Map<string, 'disconnected' | 'stale'>();
  feedIssue(id: string) { return this.issues.get(id); }

  private disconnected(ids: string[]) {
    let changed = false;
    for (const id of ids) {
      if (!this.entries.has(id) || this.issues.get(id) === 'disconnected') continue;
      this.issues.set(id, 'disconnected');
      changed = true;
    }
    if (changed) this.notify();
  }
  private eventSource: EventSource | null = null;
  private reconnectTimer: number | null = null;
  private reconnectAttempts = 0;
  private streamTimer: number | null = null;
  private streamSignature = '';
  private restController: AbortController | null = null;
  private restInflight = false;
  private restQueued = false;
  private queuedForce = false;
  private refreshTimer: number | null = null;
  private pollTimer: number | null = null;
  private visibilityBound = false;
  private animationFrame: number | null = null;

  retain(instruments: QuoteRef[]): () => void {
    const retained: QuoteRef[] = [];
    for (const instrument of instruments) {
      if (!instrument.instrument_id) {
        continue;
      }
      const existing = this.entries.get(instrument.instrument_id);
      if (existing) {
        existing.count += 1;
        if (instrument.activePortfolio) existing.liveCount += 1;
        existing.ref = { ...existing.ref, ...instrument };
      } else {
        this.entries.set(instrument.instrument_id, { ref: instrument, count: 1, liveCount: instrument.activePortfolio ? 1 : 0 });
      }
      retained.push(instrument);
    }
    if (retained.length > 0) {
      this.bindVisibility();
      const needsRefresh = instruments.some((instrument) => {
        const cached = this.quotes.get(instrument.instrument_id);
        if (!cached) return true;
        return Date.now() - timestamp(cached.retrieved_at) > REUSE_QUOTE_MS;
      });
      if (needsRefresh) {
        this.scheduleRefresh();
      }
      this.scheduleStream();
    }
    let released = false;
    return () => {
      if (released) return;
      released = true;
      for (const instrument of retained) {
        const key = instrument.instrument_id;
        const entry = this.entries.get(key);
        if (!entry) {
          continue;
        }
        entry.count -= 1;
        if (instrument.activePortfolio) entry.liveCount -= 1;
        if (entry.count <= 0) {
          this.entries.delete(key);
          this.issues.delete(key);
        }
      }
      if (this.entries.size === 0) {
        this.teardown();
      } else {
        this.scheduleStream();
      }
    };
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  get(instrumentId: string): Quote | undefined {
    return this.quotes.get(instrumentId);
  }

  refresh(force = true): void {
    this.queuedForce = this.queuedForce || force;
    this.scheduleRefresh(0);
  }

  private notify(): void {
    for (const listener of this.listeners) {
      listener();
    }
  }

  private bindVisibility(): void {
    if (this.visibilityBound || typeof document === 'undefined') {
      return;
    }
    this.visibilityBound = true;
    document.addEventListener('visibilitychange', this.handleVisibility);
  }

  private handleVisibility = (): void => {
    if (document.hidden) {
      this.closeStream();
      this.stopPolling();
      return;
    }
    this.scheduleRefresh();
    this.ensureStream();
  };

  private identifiers(): string[] {
    return [...this.entries.keys()].sort();
  }

  private scheduleRefresh(delay = REFRESH_DEBOUNCE_MS): void {
    if (typeof window === 'undefined') {
      return;
    }
    if (this.refreshTimer !== null) {
      window.clearTimeout(this.refreshTimer);
    }
    this.refreshTimer = window.setTimeout(() => {
      this.refreshTimer = null;
      void this.fetchQuotes();
    }, delay);
  }

  private async fetchQuotes(): Promise<void> {
    if (typeof document !== 'undefined' && document.hidden) {
      return;
    }
    const ids = this.identifiers();
    if (ids.length === 0) {
      return;
    }
    if (this.restInflight) {
      this.restQueued = true;
      return;
    }
    const requested = new Map(this.entries);
    const force = this.queuedForce;
    this.queuedForce = false;
    this.restInflight = true;
    this.restController?.abort();
    const controller = new AbortController();
    this.restController = controller;
    const timeout = window.setTimeout(() => controller.abort(), 30_000);
    try {
      const url = buildApiUrl(QUOTES_PATH, { instrument_id: ids, force });
      const response = await fetch(url, { signal: controller.signal, headers: { Accept: 'application/json' } });
      if (!response.ok) {
        throw new Error(`Quote request failed: HTTP ${response.status}`);
      }
      const payload = (await response.json()) as { quotes: Quote[] };
      if (controller.signal.aborted || controller !== this.restController) return;
      validateFinancialResponse(QUOTES_PATH, payload, 'GET');
      let changed = false;
      for (const quote of payload.quotes) {
        if (requested.get(quote.instrument_id) !== this.entries.get(quote.instrument_id)) continue;
        if (this.merge(quote)) {
          changed = true;
        }
      }
      if (changed) {
        this.notify();
      }
      this.startPolling();
    } catch {
      if (controller === this.restController) {
        if (this.eventSource?.readyState !== 1) this.disconnected(ids);
        this.startPolling();
      }
    } finally {
      window.clearTimeout(timeout);
      if (controller === this.restController) {
        this.restInflight = false;
        this.restController = null;
        if (this.restQueued) {
          this.restQueued = false;
          this.scheduleRefresh(0);
        }
      }
    }
  }

  private merge(quote: Quote): boolean {
    const entry = this.entries.get(quote.instrument_id);
    if (!entry || (entry.ref.currency && entry.ref.currency !== quote.currency)) {
      return false;
    }
    const previous = this.quotes.get(quote.instrument_id);
    const next = resolveQuoteUpdate(previous, quote);
    const issue = quote.price == null || quote.freshness === 'unavailable' ? 'disconnected'
      : quote.is_stale || quote.freshness === 'stale' ? 'stale' : undefined;
    const before = this.issues.get(quote.instrument_id);
    if (issue) this.issues.set(quote.instrument_id, issue);
    else if (next || quote.quote_time === previous?.quote_time) this.issues.delete(quote.instrument_id);
    if (!next) {
      return before !== this.issues.get(quote.instrument_id);
    }
    this.quotes.delete(quote.instrument_id);
    this.quotes.set(quote.instrument_id, next);
    if (this.quotes.size > 512) {
      const oldest = [...this.quotes.keys()].find(key => !this.entries.has(key));
      if (oldest) this.quotes.delete(oldest);
    }
    return true;
  }

  private streamUrl(ids: string[], live: string[]): string {
    return buildApiUrl(STREAM_PATH, { instrument_id: ids, live });
  }

  // The selected instrument and the watchlist resolve independently. Coalesce
  // their changes before replacing an otherwise healthy SSE connection.
  private scheduleStream(): void {
    if (typeof window === 'undefined' || this.streamTimer !== null) return;
    this.streamTimer = window.setTimeout(() => {
      this.streamTimer = null;
      this.ensureStream();
    }, REFRESH_DEBOUNCE_MS);
  }

  private ensureStream(): void {
    if (typeof window === 'undefined' || typeof EventSource === 'undefined') {
      return;
    }
    if (document.hidden) {
      return;
    }
    const ids = this.identifiers();
    if (ids.length === 0) {
      this.closeStream();
      return;
    }
    const live = ids.filter(id => (this.entries.get(id)?.liveCount ?? 0) > 0);
    const signature = `${ids.join(',')}|${live.join(',')}`;
    if (this.eventSource && this.streamSignature === signature) {
      return;
    }
    this.closeStream();
    this.streamSignature = signature;
    const source = new EventSource(this.streamUrl(ids, live));
    this.eventSource = source;
    source.addEventListener('quote', (event) => {
      try {
        const quote = JSON.parse((event as MessageEvent<string>).data) as Quote;
        validateQuote(quote);
        if (this.eventSource === source && this.merge(quote) && this.animationFrame === null) {
          this.animationFrame = window.requestAnimationFrame(() => {
            this.animationFrame = null;
            this.notify();
          });
        }
      } catch {
        if (this.eventSource === source) this.startPolling();
      }
    });
    source.onopen = () => {
      if (this.eventSource !== source) return;
      this.reconnectAttempts = 0;
      this.stopPolling();
    };
    source.onerror = () => {
      if (this.eventSource !== source) return;
      this.disconnected(ids);
      this.startPolling();
      // A CONNECTING stream already has a browser-managed retry. A CLOSED
      // stream does not, so retry it explicitly while consumers remain.
      if (source.readyState !== EventSource.CLOSED || this.reconnectTimer !== null) return;
      const delay = Math.min(30_000, 1000 * 2 ** Math.min(5, this.reconnectAttempts++));
      this.reconnectTimer = window.setTimeout(() => {
        this.reconnectTimer = null;
        if (this.eventSource !== source) return;
        this.closeStream();
        this.ensureStream();
      }, delay * (0.8 + Math.random() * 0.2));
    };
  }

  private closeStream(): void {
    if (this.streamTimer !== null) {
      window.clearTimeout(this.streamTimer);
      this.streamTimer = null;
    }
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.eventSource) {
      this.eventSource.close();
      this.eventSource = null;
    }
    this.streamSignature = '';
  }

  private startPolling(): void {
    if (typeof window === 'undefined' || this.pollTimer !== null || this.eventSource?.readyState === 1) {
      return;
    }
    if (document.hidden) {
      return;
    }
    this.pollTimer = window.setInterval(() => {
      void this.fetchQuotes();
    }, FALLBACK_POLL_MS);
  }

  private stopPolling(): void {
    if (this.pollTimer !== null) {
      window.clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
  }

  private teardown(): void {
    if (this.visibilityBound) {
      document.removeEventListener('visibilitychange', this.handleVisibility);
      this.visibilityBound = false;
    }
    if (this.animationFrame !== null) {
      window.cancelAnimationFrame(this.animationFrame);
      this.animationFrame = null;
    }
    this.closeStream();
    this.stopPolling();
    this.reconnectAttempts = 0;
    this.restController?.abort();
    this.restController = null;
    this.restInflight = false;
    this.restQueued = this.queuedForce = false;
    if (this.refreshTimer !== null) {
      window.clearTimeout(this.refreshTimer);
      this.refreshTimer = null;
    }
  }
}

export const quoteHub = new QuoteHub();
export type { QuoteHub };
