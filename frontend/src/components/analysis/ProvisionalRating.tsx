import { useEffect, useId, useState } from 'react';
import { apiRequest } from '../../services/api';
import type { TechnicalCounts } from '../../types/api';
import { Icon } from '../common/Icon';

interface RatingResponse {
  status: 'ready' | 'unavailable';
  confirmed_candle_count?: number;
  summary?: Record<'overall' | 'moving_averages' | 'oscillators', TechnicalCounts>;
}

export function ProvisionalRating({ instrumentId, interval }: { instrumentId: string; interval: string }) {
  const [expanded, setExpanded] = useState(false);
  const [response, setResponse] = useState<{ instrumentId: string; interval: string; rating: RatingResponse }>();
  const rating = response?.instrumentId === instrumentId && response.interval === interval ? response.rating : null;
  const detailsId = useId();

  useEffect(() => {
    if (!expanded) return;
    const controller = new AbortController();
    let pending = false;
    async function refresh() {
      if (pending || document.hidden) return;
      pending = true;
      try {
        const value = await apiRequest<RatingResponse>('/api/market/provisional-rating', {
          query: { instrument_id: instrumentId, interval }, signal: controller.signal,
        });
        if (!controller.signal.aborted) setResponse({ instrumentId, interval, rating: value });
      } catch {
        if (!controller.signal.aborted) setResponse({ instrumentId, interval, rating: { status: 'unavailable' } });
      } finally {
        pending = false;
      }
    }
    void refresh();
    const timer = window.setInterval(() => void refresh(), 10_000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [expanded, instrumentId, interval]);

  return (
    <div className="border-t border-terminal-border px-3 py-2 text-xs text-terminal-muted">
      <button type="button" aria-expanded={expanded} aria-controls={detailsId} onClick={() => setExpanded((open) => !open)}
        className="flex items-center gap-1.5 text-terminal-text">
        <Icon name={expanded ? 'chevronDown' : 'chevronRight'} size={12} />
        Provisional technical rating
      </button>
      <div id={detailsId} className="tv-analysis-disclosure" data-expanded={expanded} inert={!expanded}>
        <div>{
        rating?.status === 'ready' && rating.summary
          ? <p className="mt-1">
            Overall {rating.summary.overall.action} · Moving averages {rating.summary.moving_averages.action}
            {' · '}Oscillators {rating.summary.oscillators.action}
            {' · '}Includes the forming candle and {rating.confirmed_candle_count} completed bars.
          </p>
          : <p className="mt-1" role="status">
            {rating ? 'An eligible forming candle is unavailable.' : 'Calculating provisional rating…'}
          </p>
        }</div>
      </div>
    </div>
  );
}
