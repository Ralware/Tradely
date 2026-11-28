import { afterEach, describe, expect, it, vi } from 'vitest';
import type { TransactionRequest } from '../types/api';
import { portfolioService } from './portfolioService';

const request: TransactionRequest = {
  instrument_id: 'crypto:BINANCE:BTCUSDT',
  intent: 'BUY',
  amount: 100,
  currency: 'USDT',
  fees: 0,
  trade_time: '2026-02-01T09:30:00.000Z',
  notes: null,
  idempotency_key: 'preview-key-1',
};

function stubBrowser() {
  // apiRequest uses window timers; vitest runs in a Node environment here.
  vi.stubGlobal('window', { setTimeout, clearTimeout });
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
      trade_time: '2026-02-01T09:30:00.000Z',
    });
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
