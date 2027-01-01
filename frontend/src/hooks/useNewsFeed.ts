import { useEffect, useEffectEvent, useState } from 'react';
import { newsService, type FeedFilters, type NewsFeedResponse } from '../services/newsService';

import { portfolioService } from '../services/portfolioService';

const pageSize = 20;

interface Snapshot {
  key: string;
  response: NewsFeedResponse;
  page: number;
}

// Keep pages already being read when the head refreshes. Match the backend
// identity, not a title (corrections can share a headline).
function mergePage(previous: Snapshot | undefined, key: string, page: number, response: NewsFeedResponse): Snapshot {
  const old = previous?.key === key ? previous : undefined;
  const retain = old && (old.page > 1 || page > 1 || (response.stale && response.items.length === 0) || response.provider_status === 'unavailable');
  const prior = retain ? old.response.items : [];
  const candidates = page === 1 ? [...response.items, ...prior] : [...prior, ...response.items];
  const ids = new Set<string>();
  const urls = new Set<string>();
  const items = candidates.filter(item => {
    if (ids.has(item.id) || (item.canonical_url && urls.has(item.canonical_url))) return false;
    ids.add(item.id);
    if (item.canonical_url) urls.add(item.canonical_url);
    return true;
  });
  const count = response.stale || response.provider_status === 'unavailable'
    ? Math.max(response.count, items.length) : response.count;
  const loaded = Math.min(Math.max(1, Math.ceil(count / pageSize)), Math.max(page, old?.page ?? 1));
  return { key, page: loaded, response: { ...response, count, items: items.slice(0, count) } };
}

const cache = new Map<string, { snapshot: Snapshot; expires: number }>();

export function useNewsFeed(instrumentId: string, symbol: string, filters: FeedFilters, enabled = true, poll = true) {
  const { dateFrom, dateTo, scope, category, publisher, sentiment, q, geography, sort } = filters;
  const watchlist = scope === 'watchlist' && !instrumentId
    ? portfolioService.getCachedWatchlist()?.items.map(item => item.instrument_id ?? item.symbol) : undefined;
  const key = JSON.stringify([instrumentId, symbol, dateFrom, dateTo, scope, category, publisher, sentiment, q, geography, sort, watchlist]);
  const [request, setRequest] = useState({ key, page: 1, revision: 0 });
  if (request.key !== key) setRequest({ key, page: 1, revision: 0 });
  const page = request.key === key ? request.page : 1;
  const revision = request.key === key ? request.revision : 0;
  const requestKey = JSON.stringify([key, page, revision]);
  const [result, setResult] = useState<{ request: string; snapshot?: Snapshot; error?: string }>();
  const snapshot = enabled ? (result?.snapshot?.key === key ? result.snapshot : cache.get(key)?.snapshot) : undefined;
  const currentSnapshot = useEffectEvent(() => snapshot);
  const feed = snapshot?.response;
  const error = result?.request === requestKey ? result.error : undefined;
  const loading = enabled && result?.request !== requestKey;

  function requestPage(next: number) {
    setRequest(current => ({ key, page: next, revision: current.revision + 1 }));
  }

  useEffect(() => {
    if (!enabled) return;
    const cached = cache.get(key);
    if (!revision && page === 1 && cached && cached.expires > Date.now()) {
      setResult({ request: requestKey, snapshot: cached.snapshot });
      return;
    }
    const controller = new AbortController();
    const options = { page, pageSize, dateFrom, dateTo, scope, category, publisher, sentiment, q, geography, sort,
      signal: controller.signal };
    // Avoid an extra network request during a same-turn mount/cleanup.
    const pending = Promise.resolve().then(() => {
      controller.signal.throwIfAborted();
      return instrumentId
        ? newsService.symbolFeed(instrumentId, symbol || instrumentId.split(":").at(-1) || instrumentId, options)
        : newsService.generalFeed(options);
    });
    void pending.then(response => {
      if (controller.signal.aborted) return;
      if (instrumentId && ((response.instrument && response.instrument.instrument_id !== instrumentId)
          || (symbol && response.symbol && response.symbol !== symbol))) {
        throw new Error('News returned for another listing.');
      }
      if (response.page != null && response.page !== page) throw new Error('Unexpected news page.');
      const incoming = mergePage(currentSnapshot(), key, page, response);
      const transient = response.stale || ['pending', 'refreshing', 'error'].includes(response.refresh_status ?? '');
      cache.delete(key);
      // Keep the active reader unbounded, but limit memory used by inactive queries.
      if (incoming.page <= 5) {
        cache.set(key, { snapshot: incoming, expires: Date.now() + (transient ? 0 : 30_000) });
        if (cache.size > 32) cache.delete(cache.keys().next().value!);
      }
      setResult({ request: requestKey, snapshot: incoming });
    }).catch((caught: unknown) => {
      if (!controller.signal.aborted) setResult(current => ({ request: requestKey,
        snapshot: current?.snapshot?.key === key ? current.snapshot : cache.get(key)?.snapshot,
        error: caught instanceof Error ? caught.message : 'News could not be loaded.' }));
    });
    return () => controller.abort();
  }, [enabled, key, requestKey, revision, page, instrumentId, symbol, dateFrom, dateTo, scope, category, publisher, sentiment, q, geography, sort]);

  const refreshing = !error && (feed?.refresh_status === 'refreshing' || feed?.refresh_status === 'pending');
  useEffect(() => {
    if (!enabled || !poll || loading) return;
    const refresh = () => {
      if (!document.hidden) setRequest(current => ({ key, page: 1, revision: current.revision + 1 }));
    };
    const remaining = (cache.get(key)?.expires ?? 0) - Date.now();
    const delay = refreshing ? 2000 : error || remaining <= 0 ? 60_000 : remaining;
    const timer = window.setTimeout(refresh, delay);
    const resume = () => { if ((cache.get(key)?.expires ?? 0) <= Date.now()) refresh(); };
    document.addEventListener('visibilitychange', resume);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', resume);
    };
  }, [key, enabled, poll, loading, refreshing, error, requestKey]);

  return { feed, articles: feed?.items ?? [], error, loading, refreshing, requestPage, page: snapshot?.page ?? 1,
    canLoadMore: snapshot && snapshot.page * pageSize < snapshot.response.count };
}
