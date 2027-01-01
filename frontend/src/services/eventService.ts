import { useEffect, useState } from 'react';
import { apiRequest, type QueryParams } from './api';

export type Horizon = {
  minutes: number; status: string; return_pct: number | null; benchmark_pct: number | null;
  adjusted_pct: number | null; reference_at: number | null; observed_at: number | null;
  reference_price: number | null; price: number | null; direction: string; adjusted_direction: string;
  target_at: number | null; elapsed_seconds: number | null; completeness: number;
  resolution: string | null; source: string | null;
};
export type EventBar = { time: number; open: number; high: number; low: number; close: number; volume: number | null };
type Metrics = {
  status?: string; volume_unit?: string; volume_basis?: string; pre_volume?: number; post_volume?: number;
  relative_volume?: number; volume_change_pct?: number; peak_volume?: number; volume_z?: number; spikes?: number[];
  pre_volatility?: number; post_volatility?: number; expansion?: number; pre_atr?: number; post_atr?: number;
  max_range?: number; gap_pct?: number; up_pct?: number; down_pct?: number; drawdown_pct?: number;
  largest_move_pct?: number; up_seconds?: number; down_seconds?: number; pre_trend_pct?: number;
  post_trend_pct?: number; path_end?: number; path_complete?: boolean;
};
export type MarketEvent = {
  hypotheses?: string[];
  event_id: string; instrument_id: string; symbol: string; title: string; direction: string;
  divergent_minutes?: number[]; published_at: number | null; first_seen_at: number; latest_publication: number | null; occurred_at: number | null;
  timestamp_quality: string; publishers: string[]; source_count: number; relevance: number;
  confirmation: string; category: string; subtype: string; confidence: number; calculated_at: number | null;
  articles?: { article_id: string; title: string; article_url: string; published_at: number | null; publisher: string | null }[];
  reaction: {
    status: string; horizons?: Horizon[]; metrics?: Metrics; benchmark?: string; chart?: EventBar[];
    reduced_precision?: boolean; first_tradable_at?: number; scheduled_open?: number; threshold_pct?: number;
    session_closed_at_publication?: boolean; clock?: string; source?: string; resolution?: string; calendar_estimated?: boolean;
    dataset?: { adjustment: string; basis_status: string; revision: number; cache_only: boolean; provider_unavailable: boolean };
  };
};
export type EventPage = { items: MarketEvent[]; count: number; page: number; page_size: number };
export type Study = {
  status: string; minutes: number; matched: number; independent_events: number; effective_n: number; overlaps: number;
  timeline: { event_id: string; published_at: number; title: string; return_pct: number }[];
  statistics?: {
    mean: number; median: number; sd: number; positive_pct: number; negative_pct: number; mean_adjusted: number;
    relative_volume_n: number; expansion_n: number; adjusted_n: number; percentiles: number[]; mean_ci?: number[]; relative_volume: number; expansion: number;
    distribution: { low: number; high: number; count: number }[]; curve: { minutes: number; mean: number; n: number }[];
  };
};
export type IntelligenceStatus = { running: boolean; categories: Record<string, string[]>; horizons: number[] };

export function eventKey(item: Pick<MarketEvent, 'instrument_id'|'event_id'>) {
  return item.instrument_id + '/' + item.event_id;
}
export function horizonLabel(m: number) {
  return m % 1440 === 0 ? m / 1440 + 'd' : m % 60 === 0 ? m / 60 + 'h' : m + 'm';
}
export function number(value?: number | null, suffix = '') {
  return value == null || !Number.isFinite(value) ? '—' : value.toLocaleString(undefined,
    { maximumFractionDigits: Math.abs(value) < .01 ? 8 : 2 }) + suffix;
}
export function utc(stamp?: number | null) {
  return stamp == null ? 'Unavailable' : new Date(stamp * 1000).toISOString().slice(0, 19).replace('T',' ') + ' UTC';
}

// Never carry a live result over to a different replay instant, event or listing.
export function useEventRequest<T>(path: string, params: QueryParams, interval = 0, enabled = true, revision = 0) {
  const key = JSON.stringify([path, params]);
  const [response, setResponse] = useState<{ key: string; data?: T; error?: string }>();
  useEffect(() => {
    if (!enabled) return;
    const [url, query] = JSON.parse(key) as [string, QueryParams];
    const controller = new AbortController();
    let timer: number;
    async function load() {
      try {
        const data = await apiRequest<T>('/api/news/' + url, { query, signal: controller.signal });
        if (controller.signal.aborted) return;
        setResponse(previous => previous?.key === key && JSON.stringify(previous.data) === JSON.stringify(data)
          ? previous : { key, data });
        const pending = url === 'event-studies' && (data as Study).status === 'pending';
        if (pending || interval) timer = window.setTimeout(()=>void load(), pending ? 1500 : interval);
      } catch {
        if (!controller.signal.aborted) setResponse({ key, error: 'Event data unavailable.' });
      }
    }
    void load();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [key, enabled, interval, revision]);
  return response?.key === key && enabled ? response : undefined;
}
