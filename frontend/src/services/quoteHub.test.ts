import { describe, expect, it, vi } from 'vitest';
import type { Quote } from '../types/api';
import { validateFinancialResponse, validateQuote } from './financialResponse';
import { quoteHub, resolveQuoteUpdate } from './quoteHub';

function quote(overrides: Partial<Quote> = {}): Quote {
  return {
    instrument_id: 'crypto:BINANCE:BTCUSDT',
    symbol: 'BTCUSDT',
    market: 'crypto',
    exchange: 'BINANCE',
    currency: 'USDT',
    provider: 'Binance Spot Public Market Data',
    price: 100,
    previous_close: 95,
    day_change: 5,
    day_change_pct: 5.26,
    day_high: 102,
    day_low: 94,
    volume: 1000,
    quote_time: '2026-01-01T00:00:00+00:00',
    retrieved_at: '2026-01-01T00:00:01+00:00',
    quote_type: 'real_time',
    freshness: 'live',
    is_stale: false,
    age_seconds: 1,
    market_status: '24/7',
    error: null,
    ...overrides,
  };
}

describe('resolveQuoteUpdate', () => {
  it('accepts the first quote for an instrument', () => {
    const candidate = quote();
    expect(resolveQuoteUpdate(undefined, candidate)).toBe(candidate);
  });

  it('accepts a newer live tick', () => {
    const current = quote();
    const candidate = quote({
      price: 101,
      quote_time: '2026-01-01T00:00:10+00:00',
      retrieved_at: '2026-01-01T00:00:11+00:00',
    });
    expect(resolveQuoteUpdate(current, candidate)?.price).toBe(101);
  });

  it('never lets an older tick overwrite a newer price', () => {
    const current = quote({
      price: 101,
      quote_time: '2026-01-01T00:00:10+00:00',
      retrieved_at: '2026-01-01T00:00:11+00:00',
    });
    const candidate = quote({
      price: 99,
      quote_time: '2026-01-01T00:00:05+00:00',
      retrieved_at: '2026-01-01T00:00:06+00:00',
    });
    expect(resolveQuoteUpdate(current, candidate)).toBeNull();
  });

  it('does not erase a valid price with an unavailable response', () => {
    const current = quote();
    const candidate = quote({
      price: null,
      quote_type: 'unavailable',
      freshness: 'unavailable',
      quote_time: null,
      retrieved_at: '2026-01-01T00:00:20+00:00',
      error: null,
    });
    expect(resolveQuoteUpdate(current, candidate)).toBeNull();
  });

  it('updates metadata when the price and quote timestamp are unchanged', () => {
    const current = quote();
    const candidate = quote({
      retrieved_at: '2026-01-01T00:00:20+00:00',
      freshness: 'delayed',
    });
    const merged = resolveQuoteUpdate(current, candidate);
    expect(merged?.price).toBe(100);
    expect(merged?.freshness).toBe('delayed');
  });

  it('ignores identical replays instead of triggering re-renders', () => {
    const current = quote();
    expect(resolveQuoteUpdate(current, quote())).toBeNull();
  });

  it('rejects a quote without instrument identity', () => {
    expect(resolveQuoteUpdate(undefined, quote({ instrument_id: '' }))).toBeNull();
  });
});

it('releases the visibility handler only after the last quote consumer leaves', () => {
  const addEventListener = vi.fn();
  const removeEventListener = vi.fn();
  vi.stubGlobal('document', { addEventListener, removeEventListener });
  try {
    const instrument = { instrument_id: 'crypto:BINANCE:BTCUSDT', symbol: 'BTCUSDT',
      market: 'crypto' as const, exchange: 'BINANCE' };
    const first = quoteHub.retain([instrument]);
    const last = quoteHub.retain([instrument]);
    expect(addEventListener).toHaveBeenCalledTimes(1);
    first();
    expect(removeEventListener).not.toHaveBeenCalled();
    last();
    expect(removeEventListener).toHaveBeenCalledWith('visibilitychange', addEventListener.mock.calls[0][1]);
    quoteHub.retain([instrument])();
    expect(addEventListener).toHaveBeenCalledTimes(2);
    expect(removeEventListener).toHaveBeenCalledTimes(2);
  } finally {
    vi.unstubAllGlobals();
  }
});

it('rejects malformed prices, identities and times on both transports', () => {
  for (const change of [{ price: NaN }, { volume: -1 }, { symbol: 'ETH' }, { retrieved_at: 'bad' }]) {
    const row = quote(change);
    expect(() => validateQuote(row)).toThrow();
    expect(() => validateFinancialResponse('/api/market/quotes', { quotes: [quote(), row] }, 'GET')).toThrow();
  }
});

it('does not replace a tick with a conflicting price or regress its observation time', () => {
  const retrieved_at = '2026-01-02T00:00:00Z';
  expect(resolveQuoteUpdate(quote(), quote({ price: 102, retrieved_at }))).toBeNull();
  expect(resolveQuoteUpdate(quote(), quote({ quote_time: '2025-12-31T23:59:59Z', retrieved_at }))).toBeNull();
});

it('keeps a second forced refresh and rejects the whole malformed first batch', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('window', globalThis);
  vi.stubGlobal('document', { hidden: false, addEventListener: vi.fn(), removeEventListener: vi.fn() });
  const pending: Array<(value: Response) => void> = [];
  const fetch = vi.fn((url: string) => new Promise<Response>(resolve => {
    expect(url).toContain('force=true');
    pending.push(resolve);
  }));
  vi.stubGlobal('fetch', fetch);
  const row = quote();
  const release = quoteHub.retain([row]);
  try {
    quoteHub.refresh();
    await vi.advanceTimersByTimeAsync(1);
    quoteHub.refresh();
    await vi.advanceTimersByTimeAsync(1);
    expect(fetch).toHaveBeenCalledTimes(1);
    pending[0](Response.json({ quotes: [row, quote({ price: -1 })] }));
    await vi.advanceTimersByTimeAsync(5);
    expect(quoteHub.get(row.instrument_id)).toBeUndefined();
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls[1][0]).toContain('force=true');
    release();
    pending[1](Response.json({ quotes: [row] }));
    await vi.advanceTimersByTimeAsync(5);
    expect(quoteHub.get(row.instrument_id)).toBeUndefined();
  } finally {
    release();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  }
});

it('reconnects a permanently closed stream once and cancels retries on release', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('window', globalThis);
  vi.stubGlobal('document', { hidden: false, addEventListener: vi.fn(), removeEventListener: vi.fn() });
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ quotes: [] })));
  const streams: Stream[] = [];
  class Stream extends EventTarget {
    static CLOSED = 2;
    readyState = 2;
    onerror?: () => void;
    close = vi.fn();
    constructor() { super(); streams.push(this); }
  }
  vi.stubGlobal('EventSource', Stream);
  const release = quoteHub.retain([quote()]);
  try {
    await vi.advanceTimersByTimeAsync(120);
    streams[0].onerror?.();
    streams[0].onerror?.();
    await vi.advanceTimersByTimeAsync(1100);
    expect(streams).toHaveLength(2);
    expect(streams[0].close).toHaveBeenCalledOnce();
    streams[1].onerror?.();
    release();
    await vi.advanceTimersByTimeAsync(35_000);
    expect(streams).toHaveLength(2);
    expect(vi.getTimerCount()).toBe(0);
  } finally {
    release();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  }
});

it('combines startup subscriptions and keeps the stream when the selected row changes', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('window', globalThis);
  vi.stubGlobal('document', { hidden: false, addEventListener: vi.fn(), removeEventListener: vi.fn() });
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ quotes: [] })));
  const urls: string[] = [];
  vi.stubGlobal('EventSource', class extends EventTarget {
    close = vi.fn();
    constructor(url: string) { super(); urls.push(url); }
  });
  const second = quote({ instrument_id: 'crypto:BINANCE:ETHUSDT', symbol: 'ETHUSDT' });
  const selected = quoteHub.retain([quote()]);
  const list = quoteHub.retain([quote(), second]);
  try {
    await vi.advanceTimersByTimeAsync(125);
    selected();
    await vi.advanceTimersByTimeAsync(125);
    expect(urls).toHaveLength(1);
    expect(new URL(urls[0], 'http://localhost').searchParams.getAll('instrument_id'))
      .toEqual([quote().instrument_id, second.instrument_id]);
  } finally {
    selected();
    list();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  }
});
