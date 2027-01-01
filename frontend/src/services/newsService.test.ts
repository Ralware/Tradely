import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiRequest } from './api';
import { newsService, safeArticleHref } from './newsService';
import { localDateToApiBound } from './newsDateRange';
import type { NewsFeedResponse, NewsSearchResponse } from './newsService';

vi.mock('./api', () => ({ apiRequest: vi.fn() }));
const requestMock = vi.mocked(apiRequest);

const emptyFeed: NewsFeedResponse = {
  items: [], count: 0, page: 1, page_size: 5, stale: false,
  symbol: 'TEST', yahoo_symbol: 'TEST',
};

describe('newsService', () => {
  beforeEach(() => requestMock.mockReset());

  it('rejects credential-bearing and non-web article links', () => {
    expect(safeArticleHref('https://example.org@other.example/news')).toBeNull();
    expect(safeArticleHref('data:text/plain,example')).toBeNull();
    expect(safeArticleHref('https://example.org/news')).toBe('https://example.org/news');
  });

  it('deduplicates identical feeds without coupling cancellation or other symbols', async () => {
    requestMock.mockResolvedValue(emptyFeed);
    const controller = new AbortController();
    const first = newsService.symbolFeed('listing', 'AAA');
    expect(newsService.symbolFeed('listing', 'AAA')).toBe(first);
    const second = newsService.symbolFeed('listing', 'BBB');
    const isolated = newsService.symbolFeed('listing', 'AAA', { signal: controller.signal });
    expect(requestMock).toHaveBeenCalledTimes(3);
    expect(requestMock.mock.lastCall?.[1]?.signal).toBe(controller.signal);
    await Promise.all([first, second, isolated]);
  });

  it('sends canonical identity and date filters and always fetches fresh data', async () => {
    requestMock.mockResolvedValue(emptyFeed);
    const instrumentId = 'global:NASDAQ:NEWS-TEST-1';
    const filters = { page: 1, pageSize: 5, dateFrom: '2025-01-01', dateTo: '2025-01-31' };

    await newsService.symbolFeed(instrumentId, 'TEST', filters);
    await newsService.symbolFeed(instrumentId, 'TEST', filters);

    expect(requestMock).toHaveBeenCalledTimes(2);
    expect(requestMock).toHaveBeenCalledWith('/api/news/TEST', expect.objectContaining({
      query: {
        instrument_id: instrumentId, page: 1, page_size: 5,
        q: undefined,
        date_from: localDateToApiBound('2025-01-01'),
        date_to: localDateToApiBound('2025-01-31', true),
      },
      timeoutMs: 15_000,
    }));
  });

  it('does not cache general feeds for different or repeated date ranges', async () => {
    requestMock.mockResolvedValue(emptyFeed);
    const firstRange = { page: 1, pageSize: 20, dateFrom: '2026-10-23', dateTo: '2026-11-23' };
    const secondRange = { page: 1, pageSize: 20, dateFrom: '2026-09-23', dateTo: '2026-10-23' };

    await newsService.generalFeed(firstRange);
    await newsService.generalFeed(secondRange);
    await newsService.generalFeed(firstRange);

    expect(requestMock).toHaveBeenCalledTimes(3);
  });

  it('searches supported Yahoo Finance listings through the backend service', async () => {
    const result: NewsSearchResponse = {
      query: 'Acme', count: 1, provider: 'Yahoo Finance',
      items: [{
        instrument_id: 'global:NASDAQ:ACME', symbol: 'ACME', yahoo_symbol: 'ACME',
        name: 'Acme Corporation', exchange: 'NASDAQ', market: 'global',
        instrument_type: 'Equity', instrument: {} as NewsSearchResponse['items'][number]['instrument'],
      }],
    };
    requestMock.mockResolvedValue(result);

    await expect(newsService.search('Acme')).resolves.toEqual(result);
    expect(requestMock).toHaveBeenCalledWith('/api/news/search', expect.objectContaining({
      query: { q: 'Acme' }, timeoutMs: 12_000,
    }));
  });
});
