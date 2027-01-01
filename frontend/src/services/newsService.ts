import type { MarketEvent } from './eventService';
import { apiRequest } from './api';

import { localDateToApiBound } from './newsDateRange';

export function safeArticleHref(value: string): string | null {
  try {
    const url = new URL(value);
    if (url.username || url.password || !/^(?:[a-z0-9-]+\.)+[a-z]{2,63}$/i.test(url.hostname)
        || /\.(localhost|internal|local)$/i.test(url.hostname) || url.port) return null;
    return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null;
  } catch {
    return null;
  }
}

export interface NewsArticle {
  events?: MarketEvent[];
  evidence?: string[];
  countries?: string[];
  regions?: string[];
  research_hypotheses?: string[];
  cluster_id?: string;
  provider_seen_at?: string | null;
  occurred_at?: string | null;
  provider_updated_at?: string | null;
  language?: string | null;
  id: string;
  title: string;
  summary: string | null;
  publisher: string | null;
  published_at: string | null;
  article_url: string;
  thumbnail_url: string | null;
  related_symbols: string[];
  primary_symbol: string | null;
  canonical_url: string | null;
  providers: string[];
  related_entities: string[];
  categories: string[];
  primary_category?: string;
  relevance_score: number;
  relevance_band: 'highly_relevant' | 'relevant' | 'potentially_relevant';
  sentiment: 'bullish' | 'bearish' | 'neutral' | 'mixed' | 'unclassified';
  sentiment_confidence: number | null;
  source_quality_score: number | null;
  direct: boolean;
  asset_class: string;
  source: string;
  first_seen_at: string;
  last_updated_at: string;
}

interface NewsListing {
  instrument_id: string;
  symbol: string;
  name: string;
  exchange: string;
  market: string;
}

export interface NewsFeedResponse {
  categories?: string[];
  locations?: string[];
  publishers?: string[];
  providers?: Record<string, string>;
  items: NewsArticle[];
  count: number;
  page: number;
  page_size: number;
  stale: boolean;
  last_updated?: string | null;
  last_successful_refresh?: string | null;
  last_attempted_refresh?: string | null;
  refresh_status?: string;
  provider_status?: string;
  error_code?: string | null;
  coverage?: string;
  instrument?: NewsListing;
  symbol?: string;
  yahoo_symbol?: string;
  market?: string;
  exchange?: string;
}

export interface NewsInstrumentCandidate {
  instrument_id: string;
  symbol: string;
  yahoo_symbol: string | null;
  name: string;
  exchange: string;
  market: string;
  instrument_type: string;
  instrument: NewsListing;
}

export interface NewsSearchResponse {
  query: string;
  items: NewsInstrumentCandidate[];
  count: number;
  provider: string;
}

export interface FeedFilters {
  scope?: string;
  sort?: string;
  category?: string;
  publisher?: string;
  sentiment?: string;
  page?: number;
  pageSize?: number;
  q?: string;
  geography?: string;
  dateFrom?: string;
  dateTo?: string;
  signal?: AbortSignal;
}

// Only share requests that are not owned by a cancellable consumer.
const inFlight = new Map<string, Promise<NewsFeedResponse>>();

function feed(path: string, filters: FeedFilters, instrumentId?: string) {
  const query = {
    instrument_id: instrumentId,
    page: filters.page ?? 1,
    page_size: filters.pageSize ?? (instrumentId ? 10 : 20),
    q: filters.q,
    geography: filters.geography,
    date_from: filters.dateFrom ? localDateToApiBound(filters.dateFrom) : undefined,
    date_to: filters.dateTo ? localDateToApiBound(filters.dateTo, true) : undefined,
    ...(filters.sort && { sort: filters.sort }),
    ...(!instrumentId && filters.scope && { scope: filters.scope }),
    ...(filters.category && { category: filters.category }),
    ...(filters.sentiment && { sentiment: filters.sentiment }),
    ...(filters.publisher && { publisher: filters.publisher }),
  };
  const options = { query, timeoutMs: 15_000 };
  if (filters.signal) return apiRequest<NewsFeedResponse>(path, { ...options, signal: filters.signal });
  const key = JSON.stringify([path, query]);
  const existing = inFlight.get(key);
  if (existing) return existing;
  const request = apiRequest<NewsFeedResponse>(path, options).finally(() => inFlight.delete(key));
  inFlight.set(key, request);
  return request;
}

export const newsService = {
  symbolFeed(instrumentId: string, symbol: string, filters: FeedFilters = {}) {
    return feed(`/api/news/${encodeURIComponent(symbol)}`, filters, instrumentId);
  },

  generalFeed(filters: FeedFilters) {
    return feed('/api/news', filters);
  },

  search(query: string, signal?: AbortSignal): Promise<NewsSearchResponse> {
    return apiRequest<NewsSearchResponse>('/api/news/search', {
      query: { q: query.trim() }, signal, timeoutMs: 12_000,
    });
  },
};
