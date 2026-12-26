import { DateField } from '../components/common/DateField';
import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { newsService, safeArticleHref } from '../services/newsService';
import type { NewsArticle, NewsFeedResponse, NewsInstrumentCandidate } from '../services/newsService';
import { getDefaultNewsDateRange, isCalendarDate, isValidNewsDateRange } from '../services/newsDateRange';
import { Badge } from '../components/common/Badge';
import { Button } from '../components/common/Button';
import { AnchoredPopover, revealPopoverOption } from '../components/common/AnchoredPopover';
import { Icon } from '../components/common/Icon';
import { PageHeader } from '../components/common/PageHeader';
import { InstrumentOption } from '../components/instruments/InstrumentOption';
import '../styles/news.css';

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
  const elapsed = Date.now() - date.getTime();
  const age = Math.round(Math.abs(elapsed) / 60_000);
  if (age < 60) {
    return new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' }).format(elapsed > 0 ? -age : age, 'minute');
  }
  if (age < 24 * 60) {
    const hours = Math.round(age / 60);
    return new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' }).format(elapsed > 0 ? -hours : hours, 'hour');
  }
  return new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(date);
}

function ArticleRow({ article }: { article: NewsArticle }) {
  const href = safeArticleHref(article.article_url);
  return (
    <article className="news-article group">
      {article.thumbnail_url ? (
        <img
          src={article.thumbnail_url}
          alt=""
          loading="lazy"
          referrerPolicy="no-referrer"
          className="news-thumbnail"
        />
      ) : null}
      <div className="news-article-copy">
        <div className="news-article-meta">
          <span>{article.publisher || 'Yahoo Finance'}</span>
          <span aria-hidden="true">·</span>
          <time dateTime={article.published_at ?? undefined}>{timeLabel(article.published_at)}</time>
        </div>
        {href ? (
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="news-article-title"
          >
            {article.title}
            <span className="sr-only"> (opens in a new tab)</span>
          </a>
        ) : (
          <h2 className="news-article-title">{article.title}</h2>
        )}
        {article.summary ? (
          <p className="news-article-summary">{article.summary}</p>
        ) : null}
        {article.related_symbols.length ? (
          <div className="news-symbols">
            {article.related_symbols.slice(0, 6).map((symbol) => (
              <Badge key={symbol} className="news-symbol">{symbol}</Badge>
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
          className="news-external-link"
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
    let timer: number | undefined;
    const refresh = () => setReloadToken(value => value + 1);
    const visibilityChanged = () => {
      window.clearTimeout(timer);
      if (!document.hidden) refresh();
    };
    if (!document.hidden) timer = window.setTimeout(refresh, NEWS_REFRESH_MS);
    document.addEventListener('visibilitychange', visibilityChanged);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', visibilityChanged);
    };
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
    <div className="app-page news-page text-terminal-text">
      <PageHeader title="News" subtitle="Yahoo Finance" actions={
        <Button size="sm" variant="secondary" icon="refresh" loading={loading && page === 1} disabled={Boolean(dateRangeError)}
          className="news-control"
          onClick={() => requestPage(1)}>
          Refresh News
        </Button>
      } />
      <div className="news-layout">
        <aside className="news-sidebar" role="region" aria-label="News filters">
          <div className="news-filter-heading">Yahoo Finance</div>
          <p className="news-filter-description">Filter headlines by instrument or publication date.</p>
          <div className="news-filter-search relative">
            <label className="sr-only" htmlFor="news-instrument-search">Search supported instruments</label>
            <span className="news-filter-label">Instrument</span>
            <div ref={searchAnchor} className="news-search-control">
              <Icon name="search" size={14} className="shrink-0" />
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
                className="floating-menu news-search-menu"
              >
                {suggestions.map((candidate, index) => (
                  <InstrumentOption
                    key={candidate.instrument_id}
                    id={`${resultsId}-${index}`}
                    listing={candidate}
                    active={index === activeIndex}
                    onPointerDown={(event) => event.preventDefault()}
                    onClick={() => selectInstrument(candidate)}
                  />
                ))}
              </AnchoredPopover>
          </div>

          <div className="news-date-filters">
            <DateField label="From" value={dateFrom} onChange={value => updateDateRange('news_date_from', value)} className="news-control news-date-control" />
            <DateField label="To" value={dateTo} onChange={value => updateDateRange('news_date_to', value)} className="news-control news-date-control" />
          </div>
        <div className="news-search-status" role="status">
          {searchOpen && searchError ? <span className="text-terminal-amber">{searchError}</span> :
            searchOpen && searchQuery && !searching && suggestions.length === 0 ? 'No supported Yahoo Finance listings match.' : null}
        </div>
          {selectedId ? <Button className="news-control news-general-feed" variant="secondary" onClick={clearSelection}>Back to general feed</Button> : null}
        </aside>

      <section className="news-feed" aria-label="Yahoo Finance news articles">
        <header className="news-feed-header">
          <div className="min-w-0">
            <h2 className="news-feed-title">
              {selectedId ? heading : 'Market feed'}
              {selectedId && heading !== selectedSymbol ? <span className="ml-1.5 font-medium text-terminal-accent">{selectedSymbol}</span> : null}
            </h2>
            <p className="news-feed-coverage">{selectedId ? 'Instrument headlines' : feed?.coverage || 'Watchlist headlines'}</p>
          </div>
          <div className="news-provenance">
            <p className="num">
              {feed?.stale ? <span className="mr-2 text-terminal-amber">Cached</span> : null}
              {feed?.last_updated || feed?.last_successful_refresh
                ? `Updated ${timeLabel(feed.last_updated ?? feed.last_successful_refresh ?? null)}`
                : loading ? 'Loading headlines…' : null}
            </p>
          </div>
        </header>
        <div className="news-feed-content">
        {dateRangeError ? (
          <div role="alert" className="py-12 text-center text-sm text-terminal-amber">{dateRangeError}</div>
        ) : loading && !snapshot ? (
          <div aria-label="Loading news" className="news-loading">
            {[1, 2, 3, 4].map((item) => (
              <div key={item} className="news-article news-loading-card">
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
          <div role="alert" className="news-empty-state">
            <p className="text-sm font-medium text-terminal-text">News could not be loaded</p>
            <p className="mt-1 text-xs text-terminal-muted">{error}</p>
            <Button
              className="news-control mt-3"
              size="sm"
              variant="secondary"
              icon="refresh"
              onClick={() => requestPage(1)}
            >
              Retry
            </Button>
          </div>
        ) : articles.length === 0 ? (
          <div className="news-empty-state">
            <p className="text-sm font-medium text-terminal-text">No cached headlines yet</p>
            <p className="mt-1 text-xs text-terminal-muted">
              Yahoo Finance may not have ticker-specific coverage for this instrument. Check back after the background refresh.
            </p>
            {selectedId ? (
              <Button
                className="news-control mt-3"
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
              <div role="status" className="news-refresh-warning">
                Showing previously cached headlines. Refresh issue: {error}
              </div>
            ) : null}
            {articles.map((article) => <ArticleRow key={article.id} article={article} />)}
            {canLoadMore ? (
              <div className="news-load-more">
                <Button
                  variant="secondary"
                  className="news-control"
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
    </div>
  );
}
