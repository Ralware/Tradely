import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { CandlesResponse } from '../types/api';

const mocks = vi.hoisted(() => ({
  apiRequest: vi.fn(),
}));

vi.mock('./api', () => ({ apiRequest: mocks.apiRequest }));

import { marketService } from './marketService';

const response = {
  symbol: 'BTCUSDT',
  market: 'crypto',
  exchange: 'BINANCE',
  interval: '1m',
  source: 'tradingview',
  is_adjusted: null,
  freshness: 'provider-dependent',
  is_stale: false,
  history_truncated: false,
  history_pages: 1,
  last_candle_at: '2026-11-27T18:00:00Z',
  count: 0,
  candles: [],
  warnings: [],
} as unknown as CandlesResponse;

beforeEach(() => {
  marketService.invalidateCandles();
  vi.clearAllMocks();
  mocks.apiRequest.mockResolvedValue(response);
});

describe('marketService.getCandles', () => {
  it('passes an abort signal and the poll timeout through to the shared request', async () => {
    const controller = new AbortController();
    await marketService.getCandles(
      { instrumentId: 'crypto:BINANCE:BTCUSDT', interval: '1m', days: 7, refreshLatest: true },
      controller.signal,
      { force: true, refreshLatest: true, timeoutMs: 8_000 },
    );

    expect(mocks.apiRequest).toHaveBeenCalledWith(
      '/api/market/candles',
      expect.objectContaining({
        signal: expect.any(AbortSignal),
        timeoutMs: 8_000,
      }),
    );
  });

  it('rejects an already-aborted signal without starting a request', async () => {
    const controller = new AbortController();
    controller.abort();

    await expect(marketService.getCandles(
      { instrumentId: 'crypto:BINANCE:BTCUSDT', interval: '1m' },
      controller.signal,
      { force: true },
    )).rejects.toMatchObject({ name: 'AbortError' });
    expect(mocks.apiRequest).not.toHaveBeenCalled();
  });

  it('honors an abort while the request is in flight', async () => {
    mocks.apiRequest.mockImplementation((_path: string, options: { signal?: AbortSignal }) => (
      new Promise((_resolve, reject) => {
        options.signal?.addEventListener('abort', () => {
          reject(new DOMException('aborted', 'AbortError'));
        });
      })
    ));
    const controller = new AbortController();
    const pending = marketService.getCandles(
      { instrumentId: 'crypto:BINANCE:BTCUSDT', interval: '1m' },
      controller.signal,
      { force: true },
    );
    controller.abort();

    await expect(pending).rejects.toMatchObject({ name: 'AbortError' });
    expect(mocks.apiRequest.mock.calls[0][1].signal.aborted).toBe(true);
  });

  it('keeps the shared request running until its last subscriber leaves', async () => {
    let complete!: (value: CandlesResponse) => void;
    mocks.apiRequest.mockImplementation(() => new Promise(resolve => { complete = resolve; }));
    const firstSignal = new AbortController();
    const secondSignal = new AbortController();
    const query = { instrumentId: 'crypto:BINANCE:BTCUSDT', interval: '1m' };
    const first = marketService.getCandles(query, firstSignal.signal);
    const second = marketService.getCandles(query, secondSignal.signal);
    firstSignal.abort();
    await expect(first).rejects.toMatchObject({ name: 'AbortError' });
    expect(mocks.apiRequest).toHaveBeenCalledTimes(1);
    expect(mocks.apiRequest.mock.calls[0][1].signal.aborted).toBe(false);
    complete(response);
    await expect(second).resolves.toBe(response);
  });
});
