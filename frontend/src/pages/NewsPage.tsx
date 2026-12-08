import { DateField } from '../components/common/DateField';
import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { newsService, safeArticleHref } from '../services/newsService';
import type { NewsArticle, NewsFeedResponse, NewsInstrumentCandidate } from '../services/newsService';
import { getDefaultNewsDateRange, isCalendarDate, isValidNewsDateRange } from '../services/newsDateRange';
import { Button } from '../components/common/Button';
import { AnchoredPopover, revealPopoverOption } from '../components/common/AnchoredPopover';
import { Icon } from '../components/common/Icon';
import { PageHeader } from '../components/common/PageHeader';
import '../styles/workspaces.css';

const PAGE_SIZE = 20;
const NEWS_REFRESH_MS = 10_000;

interface FeedSnapshot {
  key: string;
  response: NewsFeedResponse;
  articles: NewsArticle[];
  page: number;
}

interface FeedRequestResult {
  request: string;
  snapshot: FeedSnapshot | null;
  error: string | null;
}

function timeLabel(value: string | null): string {
  if (!value) return 'Publication time unavailable';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Publication time unavailable';
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date);
}

function ArticleRow({ article }: { article: NewsArticle }) {
  const href = safeArticleHref(article.article_url);
  return (
    <article className="group flex gap-3 border-b border-terminal-border py-2.5 last:border-b-0">
      {article.thumbnail_url ? (
        <img
          src={article.thumbnail_url}
          alt=""
          loading="lazy"
          referrerPolicy="no-referrer"
          className="news-thumbnail"
        />
      ) : null}
      <div className="min-w-0 flex-1">
        <div className="mb-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-2xs text-terminal-muted">
          <span>{article.publisher || 'Yahoo Finance'}</span>
          <span aria-hidden="true">·</span>
          <time dateTime={article.published_at ?? undefined}>{timeLabel(article.published_at)}</time>
        </div>
        {href ? (
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="text-sm font-semibold leading-5 text-terminal-text decoration-terminal-accent/60 underline-offset-4 group-hover:text-white group-hover:underline"
          >
            {article.title}
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
        ) : (
          <h2 className="text-sm font-semibold leading-5 text-terminal-text">{article.title}</h2>
        )}
        {article.summary ? (
          <p className="mt-1 line-clamp-2 text-xs leading-5 text-terminal-muted">{article.summary}</p>
        ) : null}
        {article.related_symbols.length ? (
          <div className="mt-2 flex flex-wrap gap-1">
            {article.related_symbols.slice(0, 6).map((symbol) => (
              <span
                key={symbol}
                className="rounded border border-terminal-border bg-terminal-panelAlt px-1.5 py-0.5 text-2xs text-terminal-muted"
              >
                {symbol}
              </span>
            ))}
          </div>
        ) : null}
      </div>
      {href ? (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={`Open original article: ${article.title}`}
          className="mt-0.5 hidden h-8 w-8 shrink-0 items-center justify-center rounded-md text-terminal-muted transition-colors hover:bg-terminal-hover hover:text-terminal-accent sm:flex"
        >
          <Icon name="external" size={14} />
        </a>
      ) : null}
    </article>
  );
}


export function NewsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedId = searchParams.get('news_instrument_id') ?? '';
  const selectedSymbol = searchParams.get('news_symbol') ?? '';
  const [searchText, setSearchText] = useState('');
  const [searchOpen, setSearchOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [searchResult, setSearchResult] = useState<{ query: string; items: NewsInstrumentCandidate[]; error: string | null } | null>(null);
  const searchQuery = searchText.trim();
  const matchedSearch = searchResult?.query === searchQuery ? searchResult : null;
  const suggestions = matchedSearch?.items ?? [];
  const searching = Boolean(searchQuery && !matchedSearch);
  const searchError = matchedSearch?.error;
  const searchInput = useRef<HTMLInputElement>(null);
  const searchAnchor = useRef<HTMLDivElement>(null);
  const searchPopup = useRef<HTMLDivElement>(null);
  const resultsId = useId();
  const resultsOpen = searchOpen && suggestions.length > 0;

  const [defaultRange] = useState(getDefaultNewsDateRange);
  const urlStart = searchParams.get('news_date_from') ?? '';
  const urlEnd = searchParams.get('news_date_to') ?? '';
  const dateFrom = isCalendarDate(urlStart) ? urlStart : defaultRange.dateFrom;
  const dateTo = isCalendarDate(urlEnd) ? urlEnd : defaultRange.dateTo;
  const feedKey = JSON.stringify([selectedId, selectedSymbol, dateFrom, dateTo]);
  const [requestedPage, setRequestedPage] = useState({ key: '', page: 1 });
  const page = requestedPage.key === feedKey ? requestedPage.page : 1;
  const [feedResult, setFeedResult] = useState<FeedRequestResult | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const dateRangeError = !isValidNewsDateRange(dateFrom, dateTo)
    ? 'Start date must be on or before the end date.'
    : null;
  const requestKey = JSON.stringify([feedKey, page, reloadToken]);
  const snapshot = feedResult?.snapshot?.key === feedKey && !dateRangeError ? feedResult.snapshot : null;
  const feed = snapshot?.response ?? null;
  const articles = snapshot?.articles ?? [];
  const loading = !dateRangeError && feedResult?.request !== requestKey;
  const error = feedResult?.request === requestKey ? feedResult.error : null;
  const canLoadMore = snapshot && snapshot.page * PAGE_SIZE < snapshot.response.count;

  useEffect(() => {
    setRequestedPage((current) => current.key === feedKey ? current : { key: feedKey, page: 1 });
  }, [feedKey]);

  useEffect(() => {
    if (!searchQuery) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      void newsService.search(searchQuery, controller.signal)
        .then((result) => { if (!controller.signal.aborted) setSearchResult({ query: searchQuery, items: result.items, error: null }); })
        .catch((caught: unknown) => {
          if (controller.signal.aborted) return;
          setSearchResult({ query: searchQuery, items: [], error: caught instanceof Error ? caught.message : 'Instrument search failed.' });
        });
    }, 250);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [searchQuery]);

  useLayoutEffect(() => {
    if (activeIndex >= 0 && resultsOpen) {
      revealPopoverOption(searchPopup.current, document.getElementById(`${resultsId}-${activeIndex}`));
    }
  }, [activeIndex, resultsOpen, resultsId]);

  useEffect(() => {
    if (dateRangeError) return;
    let active = true;
    const filters = { page, pageSize: PAGE_SIZE, dateFrom, dateTo };
    const request = selectedId && selectedSymbol
      ? newsService.symbolFeed(selectedId, selectedSymbol, filters)
      : newsService.generalFeed(filters);
    void request.then((result) => {
      if (!active) return;
      setFeedResult((current) => {
        const existing = page > 1 && current?.snapshot?.key === feedKey ? current.snapshot.articles : [];
        const ids = new Set(existing.map((article) => article.id));
        const items = result.items.filter((article) => {
          if (ids.has(article.id)) return false;
          ids.add(article.id);
          return true;
        });
        return { request: requestKey, snapshot: { key: feedKey, response: result, articles: [...existing, ...items], page }, error: null };
      });
    }).catch((caught: unknown) => {
      if (!active) return;
      setFeedResult((current) => ({ request: requestKey, snapshot: current?.snapshot ?? null,
        error: caught instanceof Error ? caught.message : 'News could not be loaded.' }));
    });
    return () => { active = false; };
  }, [selectedId, selectedSymbol, dateFrom, dateTo, dateRangeError, page, feedKey, requestKey]);

  // Keep the first page live without disturbing pagination the user is reading.
  useEffect(() => {
    if (page !== 1 || dateRangeError || loading) return;
    const timer = window.setTimeout(() => setReloadToken((value) => value + 1), NEWS_REFRESH_MS);
    return () => window.clearTimeout(timer);
  }, [page, dateRangeError, loading, requestKey]);

  const heading = feed?.instrument?.name || selectedSymbol;

  function selectInstrument(candidate: NewsInstrumentCandidate) {
    clearSearch();
    setRequestedPage({ key: '', page: 1 });
    setSearchParams((current) => {
      const next = new URLSearchParams(current);
      next.set('news_instrument_id', candidate.instrument_id);
      next.set('news_symbol', candidate.symbol);
      return next;
    });
  }

  function clearSelection() {
    setRequestedPage({ key: '', page: 1 });
    setSearchParams((current) => {
      const next = new URLSearchParams(current);
      next.delete('news_instrument_id');
      next.delete('news_symbol');
      return next;
    });
  }

  function clearSearch() {
    setSearchText('');
    setSearchResult(null);
    dismissSearch();
    searchInput.current?.focus({ preventScroll: true });
  }

  function dismissSearch() {
    setSearchOpen(false);
    setActiveIndex(-1);
  }

  function requestPage(next: number) {
    setRequestedPage({ key: feedKey, page: next });
    setReloadToken((value) => value + 1);
  }

  function updateDateRange(field: 'news_date_from' | 'news_date_to', value: string) {
    setRequestedPage({ key: '', page: 1 });
    setSearchParams((current) => {
      const next = new URLSearchParams(current);
      if (value) next.set(field, value);
      else next.delete(field);
      return next;
    });
  }

  return (
    <div className="app-page workstation-page text-terminal-text">
      <PageHeader title="News" subtitle="Yahoo Finance" actions={
        <Button size="sm" variant="secondary" icon="refresh" loading={loading && page === 1} disabled={Boolean(dateRangeError)}
          onClick={() => requestPage(1)}>
          Refresh News
        </Button>
      } />
      <div className="mb-3 border-b border-terminal-border pb-2" role="region" aria-label="News filters">
        <div className="grid items-end gap-2 lg:grid-cols-[minmax(0,1fr)_auto]">
          <div className="relative">
            <label className="sr-only" htmlFor="news-instrument-search">Search supported instruments</label>
            <div ref={searchAnchor} className="flex h-9 items-center gap-2 rounded-md border border-terminal-border bg-terminal-input px-2.5 transition-colors focus-within:border-terminal-accent focus-within:ring-1 focus-within:ring-terminal-accent">
              <Icon name="search" size={14} className="shrink-0 text-terminal-muted" />
              <input
                id="news-instrument-search"
                ref={searchInput}
                value={searchText}
                onChange={(event) => {
                  setSearchText(event.target.value);
                  setSearchOpen(true);
                  setActiveIndex(-1);
                }}
                onFocus={() => setSearchOpen(true)}
                onBlur={dismissSearch}
                onKeyDown={(event) => {
                  if (event.key === 'Escape') {
                    if (searchOpen) {
                      event.preventDefault();
                      event.stopPropagation();
                      dismissSearch();
                    }
                  } else if (suggestions.length && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
                    event.preventDefault();
                    setSearchOpen(true);
                    setActiveIndex((index) => event.key === 'ArrowDown'
                      ? (index + 1) % suggestions.length
                      : index <= 0 ? suggestions.length - 1 : index - 1);
                  } else if (event.key === 'Enter' && resultsOpen && suggestions[activeIndex]) {
                    event.preventDefault();
                    selectInstrument(suggestions[activeIndex]);
                  }
                }}
                placeholder="Search ticker or company"
                autoComplete="off"
                className="min-w-0 flex-1 bg-transparent text-xs text-terminal-text outline-none placeholder:text-terminal-muted/70"
                role="combobox"
                aria-autocomplete="list"
                aria-expanded={resultsOpen}
                aria-controls={resultsId}
                aria-activedescendant={resultsOpen && activeIndex >= 0 ? `${resultsId}-${activeIndex}` : undefined}
              />
              {searching ? <span className="sr-only" role="status">Searching…</span> : null}
              {searchText ? (
                <button
                  type="button"
                  onClick={clearSearch}
                  aria-label="Clear search"
                  className="flex h-5 w-5 shrink-0 items-center justify-center rounded text-terminal-muted transition-colors hover:bg-terminal-hover hover:text-terminal-text"
                >
                  <Icon name="close" size={13} />
                </button>
              ) : null}
            </div>
              <AnchoredPopover
                ref={searchPopup}
                anchorRef={searchAnchor}
                open={resultsOpen}
                onDismiss={dismissSearch}
                matchAnchorWidth
                minWidth={200}
                id={resultsId}
                role="listbox"
                aria-label="Supported instruments"
              >
                {suggestions.map((candidate, index) => (
                  <button
                    key={candidate.instrument_id}
                    id={`${resultsId}-${index}`}
                    type="button"
                    tabIndex={-1}
                    role="option"
                    aria-selected={index === activeIndex}
                    onPointerDown={(event) => event.preventDefault()}
                    onClick={() => selectInstrument(candidate)}
                    className="flex w-full items-center justify-between gap-3 rounded px-2.5 py-2 text-left transition-colors hover:bg-terminal-hover aria-selected:bg-terminal-selected"
                  >
                    <span className="min-w-0">
                      <span className="block truncate text-xs font-semibold text-terminal-text">{candidate.name}</span>
                      <span className="mt-0.5 block truncate text-2xs text-terminal-muted">
                        {candidate.symbol}
                      </span>
                    </span>
                  </button>
                ))}
              </AnchoredPopover>
          </div>

          <div className="flex flex-wrap items-end gap-2">
            <DateField label="From" value={dateFrom} onChange={value => updateDateRange('news_date_from', value)} />
            <DateField label="To" value={dateTo} onChange={value => updateDateRange('news_date_to', value)} />
          </div>
        </div>
        <div className="mt-1.5 min-h-4 text-2xs text-terminal-muted" role="status">
          {searchOpen && searchError ? <span className="text-terminal-amber">{searchError}</span> :
            searchOpen && searchQuery && !searching && suggestions.length === 0 ? 'No supported Yahoo Finance listings match.' : null}
        </div>
      </div>

      <section className="panel-surface" aria-label="Yahoo Finance news articles">
        <header className="workstation-toolbar">
          <div className="min-w-0">
            <h2 className="truncate text-xs font-semibold text-terminal-text">
              {selectedId ? heading : 'Market feed'}
              {selectedId && heading !== selectedSymbol ? <span className="ml-1.5 font-medium text-terminal-accent">{selectedSymbol}</span> : null}
            </h2>
            <p className="text-2xs text-terminal-muted">{selectedId ? 'Instrument headlines' : feed?.coverage || 'Watchlist headlines'}</p>
          </div>
          <div className="flex flex-wrap justify-end gap-2">
            <p className="num self-center text-right text-2xs text-terminal-muted">
              {feed?.stale ? <span className="mr-2 text-terminal-amber">Cached</span> : null}
              {feed?.last_updated || feed?.last_successful_refresh
                ? `Updated ${timeLabel(feed.last_updated ?? feed.last_successful_refresh ?? null)}`
                : loading ? 'Loading headlines…' : null}
            </p>
            {selectedId ? <Button size="sm" variant="ghost" onClick={clearSelection}>Back to general feed</Button> : null}
          </div>
        </header>
        <div className="px-3 sm:px-4">
        {dateRangeError ? (
          <div role="alert" className="py-12 text-center text-sm text-terminal-amber">{dateRangeError}</div>
        ) : loading && !snapshot ? (
          <div aria-label="Loading news" className="space-y-3 py-4">
            {[1, 2, 3, 4].map((item) => (
              <div key={item} className="flex gap-3 border-b border-terminal-borderSoft pb-3">
                <div className="skeleton-block news-thumbnail" />
                <div className="flex-1 space-y-2 py-1">
                  <div className="skeleton-block h-2 w-1/4" />
                  <div className="skeleton-block h-4 w-4/5" />
                  <div className="skeleton-block h-3 w-2/3" />
                </div>
              </div>
            ))}
          </div>
        ) : error && articles.length === 0 ? (
          <div role="alert" className="py-12 text-center">
            <p className="text-sm font-medium text-terminal-text">News could not be loaded</p>
            <p className="mt-1 text-xs text-terminal-muted">{error}</p>
            <Button
              className="mt-3"
              size="sm"
              variant="secondary"
              icon="refresh"
              onClick={() => requestPage(1)}
            >
              Retry
            </Button>
          </div>
        ) : articles.length === 0 ? (
          <div className="py-12 text-center">
            <p className="text-sm font-medium text-terminal-text">No cached headlines yet</p>
            <p className="mt-1 text-xs text-terminal-muted">
              Yahoo Finance may not have ticker-specific coverage for this instrument. Check back after the background refresh.
            </p>
            {selectedId ? (
              <Button
                className="mt-3"
                size="sm"
                variant="secondary"
                icon="refresh"
                onClick={() => requestPage(1)}
              >
                Retry
              </Button>
            ) : null}
          </div>
        ) : (
          <>
            {error ? (
              <div role="status" className="border-b border-terminal-border py-2 text-xs text-terminal-amber">
                Showing previously cached headlines. Refresh issue: {error}
              </div>
            ) : null}
            {articles.map((article) => <ArticleRow key={article.id} article={article} />)}
            {canLoadMore ? (
              <div className="flex justify-center py-4">
                <Button
                  variant="secondary"
                  loading={loading}
                  onClick={() => requestPage(snapshot.page + 1)}
                >
                  Load more headlines
                </Button>
              </div>
            ) : null}
          </>
        )}
        </div>
      </section>
    </div>
  );
}
