import { useEffect, useState } from 'react';
import { apiRequest } from '../../services/api';
import type { TechnicalCounts } from '../../types/api';

interface RatingResponse {
  status: 'ready' | 'unavailable';
  confirmed_candle_count?: number;
  summary?: Record<'overall' | 'moving_averages' | 'oscillators', TechnicalCounts>;
}

export function ProvisionalRating({ instrumentId, interval }: { instrumentId: string; interval: string }) {
  const [expanded, setExpanded] = useState(false);
  const [rating, setRating] = useState<RatingResponse | null>(null);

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
        if (!controller.signal.aborted) setRating(value);
      } catch {
        if (!controller.signal.aborted) setRating({ status: 'unavailable' });
      } finally {
        pending = false;
      }
    }
    void refresh();
    const timer = window.setInterval(refresh, 10_000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [expanded, instrumentId, interval]);

  return (
    <details className="border-t border-terminal-border px-3 py-2 text-xs text-terminal-muted"
      onToggle={(event) => setExpanded(event.currentTarget.open)}>
      <summary className="cursor-pointer text-terminal-text">Provisional technical rating</summary>
      {expanded && (
        rating?.status === 'ready' && rating.summary
          ? <p className="mt-1">
            Overall {rating.summary.overall.action} · Moving averages {rating.summary.moving_averages.action}
            {' · '}Oscillators {rating.summary.oscillators.action}
            {' · '}Includes the forming candle and {rating.confirmed_candle_count} completed bars.
          </p>
          : <p className="mt-1" role="status">
            {rating ? 'An eligible forming candle is unavailable.' : 'Calculating provisional rating…'}
          </p>
      )}
    </details>
  );
}
