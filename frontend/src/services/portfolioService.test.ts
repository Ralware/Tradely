import { afterEach, describe, expect, it, vi } from 'vitest';
import type { TransactionRequest } from '../types/api';
import { pendingTransactionKey, portfolioService } from './portfolioService';

const request: TransactionRequest = {
  instrument_id: 'crypto:BINANCE:BTCUSDT',
  intent: 'BUY',
  amount: 100,
  currency: 'USDT',
  fees: 0,
  notes: null,
  idempotency_key: 'preview-key-1',
};

function stubBrowser() {
  const storage = new Map<string, string>();
  vi.stubGlobal('window', Object.assign(new EventTarget(), {
    setTimeout, clearTimeout,
    localStorage: {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => storage.set(key, value),
      removeItem: (key: string) => storage.delete(key),
    },
  }));
}

function stubFetch(payload: unknown) {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    statusText: 'OK',
    text: async () => JSON.stringify(payload),
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('amount-based transaction client', () => {
  it('sends previews to the server-authoritative preview endpoint', async () => {
    stubBrowser();
    const fetchMock = stubFetch({
      valid: true,
      error: null,
      quantity: 0.001,
      actual_amount: 100,
      requested_amount: 100,
    });

    const preview = await portfolioService.previewTransaction(request);

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/portfolio/transactions/preview');
    expect(init.method).toBe('POST');
    expect(JSON.parse(String(init.body))).toMatchObject({
      instrument_id: 'crypto:BINANCE:BTCUSDT',
      intent: 'BUY',
      amount: 100,
      currency: 'USDT',
      fees: 0,
    });
    expect(JSON.parse(String(init.body))).not.toHaveProperty('trade_time');
    expect(preview.quantity).toBe(0.001);
  });

  it('posts amounts without quantity or price fields and keeps the idempotency key', async () => {
    stubBrowser();
    const fetchMock = stubFetch({
      transaction: { id: 1, side: 'BUY', quantity: 0.001, price: 100000 },
      duplicate: false,
      positions: [],
      transactions: [],
    });

    await portfolioService.addTransaction(request);

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/portfolio/transactions');
    const body = JSON.parse(String(init.body)) as Record<string, unknown>;
    expect(body.amount).toBe(100);
    expect(body.idempotency_key).toBe('preview-key-1');
    expect(body).not.toHaveProperty('quantity');
    expect(body).not.toHaveProperty('price');
  });

  it('sends short exposure with an explicit SELL_SHORT intent', async () => {
    stubBrowser();
    const fetchMock = stubFetch({ valid: true, error: null });
    await portfolioService.previewTransaction({ ...request, intent: 'SELL_SHORT' });

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(JSON.parse(String(init.body))).toMatchObject({
      intent: 'SELL_SHORT',
      amount: 100,
    });
    expect(JSON.parse(String(init.body))).not.toHaveProperty('side');
  });

  it('preserves only the request key after a lost response and reconciles it against the ledger', async () => {
    stubBrowser();
    const fetchMock = vi.fn().mockRejectedValueOnce(new Error('connection lost'));
    vi.stubGlobal('fetch', fetchMock);
    const pending = portfolioService.addTransaction({ ...request, notes: 'Private trade note' });
    await expect(portfolioService.addTransaction({ ...request, idempotency_key: 'other' })).rejects.toThrow();
    await expect(pending).rejects.toThrow('outcome is uncertain');
    expect(pendingTransactionKey()).toBe(request.idempotency_key);
    expect(fetchMock).toHaveBeenCalledTimes(1);

    const outcome = stubFetch({ status: 'uncertain', transaction_id: null });
    await portfolioService.recoverTransaction(request.idempotency_key);
    expect(pendingTransactionKey()).toBe(request.idempotency_key);
    expect(JSON.parse(outcome.mock.calls[0][1].body)).toEqual({ idempotency_key: request.idempotency_key });
    stubFetch({ status: 'confirmed', transaction_id: 42 });
    await expect(portfolioService.recoverTransaction(request.idempotency_key)).resolves.toMatchObject({ transaction_id: 42 });
    expect(pendingTransactionKey()).toBeNull();
  });

  it('rejects a partial preview from the server', async () => {
    stubBrowser();
    stubFetch({ valid: false, error: 'Sell amount exceeds the available holdings market value' });

    const preview = await portfolioService.previewTransaction(request);

    expect(preview.valid).toBe(false);
    expect(preview.error).toContain('exceeds the available holdings');
  });
});

it('bypasses a warm portfolio snapshot and shares simultaneous manual refreshes', async () => {
  stubBrowser();
  portfolioService.invalidatePortfolioCaches();
  const fetchMock = stubFetch({ positions: [], summary: { transactions: 2 } });
  const first = await portfolioService.getPositions();
  expect(await portfolioService.getPositions()).toBe(first);
  expect(fetchMock).toHaveBeenCalledTimes(1);
  const refresh = portfolioService.getPositions(undefined, true);
  expect(portfolioService.getPositions(undefined, true)).toBe(refresh);
  await refresh;
  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(fetchMock.mock.calls[1][0]).toContain('/api/portfolio/snapshot?force=true');
});

it('keeps the same symbol on a different exchange after removal', async () => {
  stubBrowser();
  portfolioService.invalidateWatchlist();
  const items = ['NSE', 'BSE'].map(exchange => ({
    instrument_id: 'india:' + exchange + ':ABC', exchange, symbol: 'ABC', market: 'india',
  }));
  stubFetch({ items });
  await portfolioService.getWatchlist();
  stubFetch({ removed: true });
  await portfolioService.removeWatchlist({ instrumentId: items[0].instrument_id, symbol: 'ABC', market: 'india' });
  expect(portfolioService.getCachedWatchlist()?.items).toEqual([items[1]]);
  portfolioService.invalidateWatchlist();
});
