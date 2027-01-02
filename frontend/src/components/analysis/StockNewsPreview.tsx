import { ThemedSelect } from '../common/ThemedSelect';
import { ArrowUpRight, ChevronDown, ExternalLink, RefreshCw, X } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useNewsFeed } from '../../hooks/useNewsFeed';
import { getDefaultNewsDateRange } from '../../services/newsDateRange';
import { safeArticleHref } from '../../services/newsService';
import type { MarketEvent } from '../../services/eventService';
import type { Instrument } from '../../types/api';
import { EventButton, EventDialog } from './EventIntelligence';

function publishedLabel(value: string | null): string {
  if (!value) return 'Time unavailable';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'Time unavailable'
    : new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(date);
}

export function StockNewsPreview({ instrument, visible = true, onClose }: {
  instrument: Instrument; visible?: boolean; onClose?: () => void;
}) {
  const { instrument_id: id, symbol } = instrument;
  const [range] = useState(getDefaultNewsDateRange);
  const [sort, setSort] = useState(onClose ? 'newest' : 'relevance');
  const [event, setEvent] = useState<MarketEvent>();
  // The chart panel can browse the entire retained feed, including undated reports.
  const { feed, articles, loading, refreshing, error, requestPage, page, canLoadMore } = useNewsFeed(id, symbol,
    { ...(onClose ? {} : range), sort, category: '', publisher: '', sentiment: '' }, true, visible);
  if (!visible) return null;
  const pending = loading || refreshing;
  const failed = error || feed?.provider_status === 'unavailable';
  const params = new URLSearchParams({ news_instrument_id: id, news_symbol: symbol, news_sort: sort });
  const shown = onClose ? articles : articles.slice(0, 5);
  return <section className="instrument-news" aria-labelledby="stock-news-heading">
    <div className="instrument-news-head">
      <h2 id="stock-news-heading">{onClose ? symbol : instrument.name || symbol} news</h2>
      <button disabled={pending} title="Refresh news" aria-label="Refresh" onClick={() => requestPage(1)}>
        <RefreshCw aria-hidden="true" />{!onClose && 'Refresh'}
      </button>
      <Link to={'/news?' + params}>View All{onClose && <ArrowUpRight aria-hidden="true" />}</Link>
      {onClose && <button aria-label="Close news" title="Close news" onClick={onClose}><X aria-hidden="true" /></button>}
      {onClose && <div className="news-order">
        <span aria-live="polite">{feed ? shown.length + ' of ' + feed.count + ' headlines' : instrument.name}</span>
        <ThemedSelect aria-label="Sort headlines" value={sort} onChange={e => setSort(e.target.value)}>
          <option value="newest">Latest first</option><option value="relevance">Relevance</option>
        </ThemedSelect>
      </div>}
    </div>
    {pending && !articles.length && <p role="status" className="news-skeleton">Updating headlines…</p>}
    {failed && <p role="status">Instrument news is temporarily unavailable.</p>}
    {feed?.provider_status === 'partial' && <p role="status">Some sources are unavailable.</p>}
    {!pending && !failed && !feed?.items.length && <p>No headlines available for {symbol}.</p>}
    {!!feed?.items.length && (feed.stale || error || loading) && <p role="status">Showing cached news.</p>}
    {shown.map(article => {
      const href = safeArticleHref(article.article_url);
      return <article key={article.id}>
        <div>{article.publisher || article.providers?.join(' · ') || 'Publisher unavailable'} · <time title={article.published_at ?? undefined} dateTime={article.published_at ?? undefined}>
          {publishedLabel(article.published_at)}</time></div>
        <h3>{href ? <a href={href} target="_blank" rel="noopener noreferrer">{article.title}<ExternalLink aria-hidden="true" /></a> : article.title}</h3>
        {article.summary && article.summary.trim() !== article.title.trim() && <p>{article.summary}</p>}
        {onClose && article.events?.map(item => <EventButton item={item} open={setEvent} key={item.event_id} />)}
      </article>;
    })}
    {onClose && canLoadMore && <button className="news-more" disabled={pending}
      onClick={() => requestPage(page + 1)}>Load more headlines<ChevronDown aria-hidden="true" /></button>}
    {event && <EventDialog event={event} close={() => setEvent(undefined)} />}
  </section>;
}
