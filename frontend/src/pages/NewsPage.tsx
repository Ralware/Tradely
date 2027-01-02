import { ThemedSelect } from '../components/common/ThemedSelect';
import { EventButton, EventDialog, EventList } from '../components/analysis/EventIntelligence';
import { eventKey, type MarketEvent } from '../services/eventService';
import { localDateToApiBound } from '../services/newsDateRange';
import { X, ExternalLink, Clock3, RefreshCw, ArrowLeft } from 'lucide-react';
import { DateField } from '../components/common/DateField';
import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { newsService, safeArticleHref } from '../services/newsService';
import { useNewsFeed } from '../hooks/useNewsFeed';
import type { NewsArticle, NewsInstrumentCandidate } from '../services/newsService';
import { getDefaultNewsDateRange, isCalendarDate, isValidNewsDateRange } from '../services/newsDateRange';
import '../styles/news.css';
import { Button } from '../components/common/Button';
import { AnchoredPopover, revealPopoverOption } from '../components/common/AnchoredPopover';
import { PageHeader } from '../components/common/PageHeader';
import { InstrumentOption } from '../components/instruments/InstrumentOption';

const scopes = [
  ['all', 'All News'], ['watchlist', 'Watchlist'], ['world', 'World'], ['politics', 'Politics'],
  ['geopolitics', 'Geopolitics'], ['conflict', 'War & Conflict'], ['economics', 'Economy'],
  ['finance', 'Finance'], ['market', 'Markets'], ['equity', 'Equities'], ['crypto', 'Crypto'],
  ['forex', 'Forex'], ['commodity', 'Commodities'], ['technology', 'Technology'],
  ['general', 'General News'], ['index', 'Indices'], ['etf', 'ETFs'],
];
const international = new Set(['all', 'world', 'politics', 'geopolitics', 'conflict', 'economics', 'finance', 'technology', 'general']);

function timeLabel(value: string | null): string {
  if (!value) return 'Publication time unavailable';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'Publication time unavailable';
  const elapsed = Date.now() - date.getTime();
  const age = Math.round(Math.abs(elapsed) / 60_000);
  if (age < 60) {
    return new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' }).format(elapsed> 0 ? -age : age, 'minute');
  }
  if (age < 24 * 60) {
    const hours = Math.round(age / 60);
    return new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' }).format(elapsed> 0 ? -hours : hours, 'hour');
  }
  return new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(date);
}

function ArticleRow({ article, open }: { article: NewsArticle; open:(item:MarketEvent)=>void }) {
  const href = safeArticleHref(article.article_url);
  const timestamp = article.published_at || article.provider_seen_at;
  const location = article.countries?.length ? article.countries : article.regions;
  const image = article.thumbnail_url;
  const thumbnail = image && /^https:\/\/(?:s\.yimg\.com\/ny\/api\/res|media\.zenfs\.com\/en)\//.test(image)
    && safeArticleHref(image) === image;
  return (
    <li className="news-card">
      {thumbnail && <img key={image} src={image} referrerPolicy="no-referrer" loading="lazy" decoding="async"
        alt="" onError={event => { event.currentTarget.hidden = true; }} />}
      <div className="article-tags">
        <strong>{article.primary_category || article.categories?.[0] || 'News'}</strong>
        {location?.length ? <span title={location.join(', ')}>{location.slice(0, 2).join(', ')}</span> : null}
      </div>
      <h2>{href ? (
        <a className="headline" href={href} target="_blank" rel="noopener noreferrer">
          {article.title} <ExternalLink aria-hidden="true" />
          <span className="sr-only"> (opens in a new tab)</span>
        </a>
      ) : article.title}</h2>
      {article.summary && article.summary.trim() !== article.title.trim() && (
        <p className="article-summary">{article.summary}</p>
      )}
      <div className="article-context">
        {article.related_symbols?.map(symbol => <strong key={symbol}>{symbol}</strong>)}
        {article.direct === false && article.primary_symbol && <span>Macro context</span>}
        {article.evidence?.filter(label => label !== 'reported').map(label => <span key={label}>{label}</span>)}
        {article.occurred_at && <span>Occurred {timeLabel(article.occurred_at)}</span>}
        {!article.published_at && article.provider_updated_at && <span>Source updated {timeLabel(article.provider_updated_at)}</span>}
        {article.research_hypotheses?.length ? <span>Research only · {article.research_hypotheses.join(', ')}</span> : null}
        {article.providers?.includes('GDELT') && <a href="https://www.gdeltproject.org/" target="_blank" rel="noopener noreferrer">GDELT Project</a>}
        {article.providers?.includes('UK Foreign, Commonwealth & Development Office') &&
          <a href="https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/" target="_blank" rel="noopener noreferrer">Crown copyright · OGL v3.0</a>}
      </div>
      {article.events?.map(item => <EventButton key={eventKey(item)} item={item} open={open} />)}
      <div className="article-source">
        <span>{article.publisher || article.providers?.join(' · ') || 'Publisher unavailable'}</span>
        <time dateTime={timestamp ?? undefined} title={timestamp ?? undefined}>
          <Clock3 aria-hidden="true" />
          {timestamp && (article.published_at ? 'Published ' : 'Discovered ')}{timeLabel(timestamp ?? null)}
        </time>
      </div>
    </li>
  );
}

export function NewsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [event, setEvent] = useState<MarketEvent>();
  const [eventRevision, setEventRevision] = useState(0);
  const intelligence = searchParams.get('news_view') === 'events';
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

  const [query, setQuery] = useState('');
  useEffect(() => {
    if (intelligence) return;
    const timer = window.setTimeout(() => setQuery(searchQuery), 300);
    return () => window.clearTimeout(timer);
  }, [searchQuery, intelligence]);
  const urlStart = searchParams.get('news_date_from') ?? '';
  const urlEnd = searchParams.get('news_date_to') ?? '';
  const scope = searchParams.get('news_scope') || 'all';
  const world = !selectedId && international.has(scope);
  const geography = world && !intelligence ? searchParams.get('news_geography') || '' : '';
  const dateFrom = isCalendarDate(urlStart) ? urlStart : '';
  const dateTo = isCalendarDate(urlEnd) ? urlEnd : '';
  const requestedSort = searchParams.get('news_sort');
  const sort = intelligence && requestedSort === 'importance' ? 'newest' : requestedSort || 'newest';
  const category = intelligence ? '' : searchParams.get('news_category') || '';
  const publisher = searchParams.get('news_publisher') || '';
  const hasInstrument = Boolean(selectedId) || scope === 'watchlist';
  const sentiment = hasInstrument ? searchParams.get('news_sentiment') || '' : '';
  const dateRangeError = !isValidNewsDateRange(dateFrom, dateTo)
    ? 'Start date must be on or before the end date.'
    : !dateTo && dateFrom > getDefaultNewsDateRange().dateTo ? 'Start date is in the future.' : null;
  const { feed, articles, loading, refreshing, error, requestPage, page, canLoadMore } = useNewsFeed(
    selectedId, selectedSymbol, { dateFrom, dateTo, scope: selectedId ? undefined : scope, sort, category, publisher, sentiment, q: query, geography },
    !dateRangeError, !intelligence,
  );

  function updateFilter(field: string, value: string) {
    const next = new URLSearchParams(searchParams);
    if (field === 'view') {
      setSearchText('');
      setQuery('');
      dismissSearch();
      if (sort === 'importance') next.delete('news_sort');
    }
    if (field === 'scope') {
      next.delete('news_geography');
      next.delete('news_instrument_id');
      next.delete('news_symbol');
      next.delete('news_category');
      next.delete('news_publisher');
      next.delete('news_sentiment');
    }
    if (value) next.set('news_' + field, value);
    else next.delete('news_' + field);
    setSearchParams(next);
  }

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
    if (activeIndex>= 0 && resultsOpen) {
      revealPopoverOption(searchPopup.current, document.getElementById(`${resultsId}-${activeIndex}`));
    }
  }, [activeIndex, resultsOpen, resultsId]);

  const heading = feed?.instrument?.name || selectedSymbol;

  function selectInstrument(candidate: NewsInstrumentCandidate) {
    clearSearch();
    setSearchParams((current) => {
      const next = new URLSearchParams(current);
      next.delete('news_publisher');
      next.delete('news_category');
      next.delete('news_geography');
      next.set('news_instrument_id', candidate.instrument_id);
      next.set('news_symbol', candidate.symbol);
      return next;
    });
  }

  function clearSelection() {
    setSearchParams((current) => {
      const next = new URLSearchParams(current);
      next.delete('news_instrument_id');
      next.delete('news_symbol');
      next.delete('news_publisher');
      next.delete('news_category');
      next.delete('news_sentiment');
      return next;
    });
  }

  function clearSearch() {
    setQuery('');
    setSearchText('');
    setSearchResult(null);
    dismissSearch();
    searchInput.current?.focus({ preventScroll: true });
  }

  function dismissSearch() {
    setSearchOpen(false);
    setActiveIndex(-1);
  }

  function updateDateRange(field: 'news_date_from' | 'news_date_to', value: string) {
    setSearchParams((current) => {
      const next = new URLSearchParams(current);
      if (value) next.set(field, value);
      else next.delete(field);
      return next;
    });
  }

  const updated = feed?.last_successful_refresh ?? feed?.last_updated;
  const controls = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    // A new query starts at its first article, even if the previous feed was scrolled.
    if (controls.current && controls.current.getBoundingClientRect().top <= 0) {
      controls.current.parentElement?.scrollIntoView({ block: 'start' });
    }
  }, [searchParams, query]);
  return (
    <div className="news">
      {event && <EventDialog event={event} close={()=>setEvent(undefined)} />}
      <div ref={controls} className="news-controls" role="region" aria-label="News filters">
        <PageHeader title="News" actions={<>
          <div className="event-tabs" role="group" aria-label="News views">
            <button aria-pressed={!intelligence} onClick={()=>updateFilter('view','')}>News Feed</button>
            <button aria-pressed={intelligence} onClick={()=>updateFilter('view','events')}>Event Intelligence</button>
          </div>
          <div className="news-lookup">
            <div ref={searchAnchor} className="news-search">
              <input
                id="news-instrument-search" maxLength={120}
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
                aria-label="Search supported instruments"
                placeholder={intelligence ? "Search symbols" : "Search headlines or symbols"}
                autoComplete="off"
                role="combobox"
                aria-autocomplete="list"
                aria-expanded={resultsOpen}
                aria-controls={resultsId}
                aria-activedescendant={resultsOpen && activeIndex>= 0 ? `${resultsId}-${activeIndex}` : undefined}/>
              {searching ? <span role="status" className="sr-only">Searching…</span> : null}
              {searchText ? (
                <button
                  type="button"
                  onClick={clearSearch}
                  className="icon-button" aria-label="Clear search" title="Clear search">
                  <X aria-hidden="true" />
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
                aria-label="Supported instruments">
                {suggestions.map((candidate, index) => (
                  <InstrumentOption
                    key={candidate.instrument_id}
                    id={`${resultsId}-${index}`}
                    listing={candidate}
                    active={index === activeIndex}
                    onPointerDown={(event) => event.preventDefault()}
                    onClick={() => selectInstrument(candidate)}/>
                ))}
              </AnchoredPopover>
          </div>
          {!intelligence && <span className="news-freshness" role="status" title={updated ?? undefined}>
            {(feed?.stale || (error && articles.length > 0)) && 'Cached · '}
            {updated ? 'Updated ' + timeLabel(updated) : refreshing && articles.length ? 'Updating…' : null}
          </span>}
          <Button loading={!intelligence && loading} disabled={Boolean(dateRangeError)}
            onClick={() => intelligence ? setEventRevision(value => value + 1) : requestPage(1)}>
            <RefreshCw aria-hidden="true" />Refresh News
          </Button>
        </>} />
        <nav className="news-scopes" aria-label="News categories">
          {scopes.slice(0, 15).map(([value, label]) =>
            <button key={value} aria-pressed={!selectedId && scope === value}
              onClick={() => updateFilter('scope', value)}>{label}</button>)}
          <ThemedSelect aria-label="Feed" title="Choose a feed" value={selectedId ? 'selected' : scope} onChange={event => updateFilter('scope', event.target.value)}>
            {selectedId && <option value="selected">{selectedSymbol}</option>}
            {scopes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </ThemedSelect>
        </nav>
        <div className="news-filters">
          <div className="news-dates">
            <DateField label="From" value={dateFrom} onChange={value => updateDateRange('news_date_from', value)} />
            <DateField label="To" value={dateTo} onChange={value => updateDateRange('news_date_to', value)} />
          </div>
          {!intelligence && world && (
            <ThemedSelect aria-label="Country or region" value={geography} onChange={event => updateFilter('geography', event.target.value)}>
              <option value="">All regions</option>
              {Array.from(new Set([geography, ...feed?.locations ?? []])).filter(Boolean).map(value =>
                <option key={value}>{value}</option>)}
            </ThemedSelect>
          )}
          <ThemedSelect aria-label="Publisher" value={publisher} onChange={event => updateFilter('publisher', event.target.value)}>
            <option value="">All publishers</option>
            {Array.from(new Set([publisher, ...feed?.publishers ?? []])).filter(Boolean).map(value =>
              <option key={value}>{value}</option>)}
          </ThemedSelect>
          {!intelligence && (
            <ThemedSelect aria-label="Category" value={category} onChange={event => updateFilter('category', event.target.value)}>
              <option value="">All categories</option>
              {Array.from(new Set([category, ...feed?.categories ?? []])).filter(Boolean).map(value =>
                <option key={value}>{value}</option>)}
            </ThemedSelect>
          )}
          {!world && (
            <ThemedSelect disabled={!hasInstrument} aria-label="Headline sentiment" value={sentiment} onChange={event => updateFilter('sentiment', event.target.value)}>
              <option value="">All sentiments</option>
              {['Bullish', 'Bearish', 'Neutral', 'Mixed', 'Unclassified'].map(value =>
                <option key={value} value={value.toLowerCase()}>{value}</option>)}
            </ThemedSelect>
          )}
          <ThemedSelect aria-label="Sort by" value={sort} onChange={event => updateFilter('sort', event.target.value)}>
            <option value="newest">Latest</option>
            <option value="relevance">Relevance</option>
            {!intelligence && <option value="importance">Importance</option>}
          </ThemedSelect>
        </div>
        <div className={intelligence || searchError ? undefined : "sr-only"} role="status">
          {searchOpen && searchError ? <span>{searchError}</span> :
            searchOpen && searchQuery && !searching && suggestions.length === 0 ? 'No matching listings.' : null}
        </div>
          {selectedId ? <Button onClick={clearSelection}><ArrowLeft aria-hidden="true" />Back to general feed</Button> : null}
      </div>
      <section aria-label="News articles">
        {selectedId && <h2>{heading} {heading !== selectedSymbol && selectedSymbol}</h2>}
        {!intelligence && feed?.provider_status === 'partial' && <p role="status">Some news sources are temporarily unavailable.</p>}
        {!intelligence && (feed?.error_code || feed?.provider_status === 'unavailable') && !error &&
          <p role="status">The news provider is unavailable. Displayed headlines may be out of date.</p>}
        {dateRangeError ? (
          <div role="alert">{dateRangeError}</div>
        ) : intelligence ? (
          <EventList revision={eventRevision} key={JSON.stringify([selectedId,scope,sort,publisher,sentiment,dateFrom,dateTo])} open={setEvent}
            params={{ instrument_id:selectedId,watchlist:!selectedId && scope==='watchlist',
              news_scope:world && scope !== 'all' ? scope : undefined,
              asset_class:!selectedId && !world && !['watchlist','market'].includes(scope) ? scope : undefined,
              date_from:localDateToApiBound(dateFrom),date_to:localDateToApiBound(dateTo,true),sort,publisher,direction:sentiment }} />
        ) : (loading || refreshing) && !articles.length ? (
          <p role="status" className="news-skeleton">Loading news…</p>
        ) : error && articles.length === 0 ? (
          <div role="alert">
            <p>News could not be loaded</p>
            <p>{error}</p>
            <Button
              onClick={() => requestPage(1)}>
              Retry
            </Button>
          </div>
        ) : articles.length === 0 ? (
          <div className="empty">
            <p>No matching headlines</p>
            <p>
              {scope === 'watchlist' && !selectedId ? 'Add instruments to your Watchlist or choose a market feed.' : 'Try a different date range or filter.'}
            </p>
            {selectedId ? (
              <Button
                onClick={() => requestPage(1)}>
                Retry
              </Button>
            ) : null}
          </div>
        ) : (
          <>
            {error ? (
              <div role="status">
                Showing previously cached headlines. Refresh issue: {error}
              </div>
            ) : null}
            <ul className="news-grid">{articles.map((article) => <ArticleRow key={article.id} article={article} open={setEvent} />)}</ul>
            {canLoadMore ? (
              <div className="feed-more">
                <Button
                  loading={loading}
                  onClick={() => requestPage(page + 1)}>
                  Load more headlines
                </Button>
              </div>
            ) : null}
          </>
        )}
      </section>
    </div>
  );
}
