import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { newsService, safeArticleHref } from '../../services/newsService';
import type { NewsArticle, NewsFeedResponse } from '../../services/newsService';
import { Button } from '../common/Button';
import { Icon } from '../common/Icon';

function publishedLabel(value: string | null): string {
  if (!value) return 'Time unavailable';
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? 'Time unavailable'
    : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date);
}

export function StockNewsPreview({ instrumentId, symbol }: { instrumentId: string; symbol: string }) {
  const navigate = useNavigate();
  const [feed, setFeed] = useState<NewsFeedResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  const [reloadToken, setReloadToken] = useState(0);
  useEffect(() => { setFeed(null); }, [instrumentId, symbol]);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const load = (initial: boolean) => {
      if (initial) setLoading(true);
      setError(false);
      void newsService.symbolFeed(instrumentId, symbol, { page: 1, pageSize: 5, signal: controller.signal })
        .then((result) => { if (active) setFeed(result); })
        .catch(() => { if (active && !controller.signal.aborted) setError(true); })
        .finally(() => { if (active && initial) setLoading(false); });
    };
    load(true);
    // Headlines are refreshed in the background so the preview stays live
    // without a full-page reload.
    const timer = window.setInterval(() => {
      if (!document.hidden && navigator.onLine) load(false);
    }, 30_000);
    return () => {
      active = false;
      controller.abort();
      window.clearInterval(timer);
    };
  }, [instrumentId, symbol, reloadToken]);

  function viewAll() {
    const params = new URLSearchParams({ news_instrument_id: instrumentId, news_symbol: symbol });
    void navigate(`/news?${params.toString()}`);
  }

  return (
    <section className="analytics-section" aria-labelledby="stock-news-heading">
      <header className="analytics-section-heading">
        <h2 id="stock-news-heading">Instrument news</h2>
        <div className="flex items-center gap-2">
        <Button size="sm" variant="secondary" icon="refresh" loading={loading} onClick={() => setReloadToken(value => value + 1)}>
          Refresh News
        </Button>
        <Button size="sm" variant="secondary" onClick={viewAll}>
          View All
          <Icon name="chevronRight" size={12} />
        </Button>
        </div>
      </header>
      {loading && !feed ? <p className="py-4 text-xs text-terminal-muted">Loading Yahoo Finance headlines…</p> : null}
      {error && !feed ? <p role="status" className="py-4 text-xs text-terminal-muted">Instrument news is temporarily unavailable.</p> : null}
      {!loading && !error && feed?.items.length === 0 ? <p className="py-4 text-xs text-terminal-muted">No cached headlines for {symbol} yet.</p> : null}
      {feed?.stale && <p className="analytics-section-note" role="status">Showing cached news.</p>}
      <div>
        {(feed?.items ?? []).slice(0, 5).map((article: NewsArticle) => {
          const href = safeArticleHref(article.article_url);
          return (
          <article key={article.id} className="flex items-start justify-between gap-3 border-b border-terminal-borderSoft py-2.5 last:border-0">
            <div className="min-w-0">
              {href ? <a href={href} target="_blank" rel="noopener noreferrer" className="line-clamp-2 text-xs font-medium leading-5 text-terminal-text underline-offset-4 hover:text-white hover:underline">
                {article.title}
              </a> : <span className="text-xs font-medium">{article.title}</span>}
              <p className="mt-1 text-2xs text-terminal-muted">
                {article.publisher || 'Yahoo Finance'} · <time dateTime={article.published_at ?? undefined}>{publishedLabel(article.published_at)}</time>
              </p>
              {article.summary && <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-terminal-muted">{article.summary}</p>}
              {article.related_symbols.length > 0 && <p className="mt-1 text-2xs text-terminal-muted">{article.related_symbols.join(' · ')}</p>}
            </div>
            {href ? <a
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={`Open: ${article.title}`}
              className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded text-terminal-muted transition-colors hover:bg-terminal-hover hover:text-terminal-accent"
            >
              <Icon name="external" size={13} />
            </a> : null}
          </article>
        );})}
      </div>
    </section>
  );
}
