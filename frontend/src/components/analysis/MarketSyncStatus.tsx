import { useEffect, useId, useRef, useState } from 'react';
import { Select } from '../common/Select';
import { Icon } from '../common/Icon';
import { WaveProgress } from '../ui/WaveProgress';
import { apiRequest } from '../../services/api';
import { portfolioService } from '../../services/portfolioService';

interface MarketSeries {
  id: number;
  instrument_id: string;
  timeframe: string;
  provider_id: string;
  last_error: string | null;
  last_success: string | null;
  latest_completed_close: number | null;
  earliest_candle: number | null;
  candle_count: number;
  status?: string;
  history_available?: boolean;
  freshness?: string;
}

interface SyncStatus {
  watchlist_count: number;
  series: MarketSeries[];
  required: MarketSeries[];
  progress: { total: number; ready: number; failed: number; rate_limited: number; running: number; pending: number; enabled: boolean };
  metrics: { candles: Record<string, number>; providers: Record<string, { requests: number; rate_limits: number }> };
  database_bytes: number;
  queue: { queue_counts?: Record<string, number>; jobs?: Record<string, number> };
  stream: { connections: number; last_event_at: string | null };
}

type SyncSummary = Pick<SyncStatus, 'progress' | 'watchlist_count'>;

const iso = (timestamp: number | null | undefined) => timestamp == null ? '—' : new Date(timestamp).toLocaleString();

export function MarketSyncStatus() {
  const detailsId = useId();
  const [summary, setSummary] = useState<SyncSummary | null>(null);
  const refreshSummary = useRef<() => void>(() => undefined);
  const refreshDetails = useRef<() => void>(() => undefined);
  const [status, setStatus] = useState<SyncStatus | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [selectionId, setSelectionId] = useState('');
  const [historyDays, setHistoryDays] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let pending = false;
    let dirty = false;
    const poll = async () => {
      clearTimeout(timer);
      if (controller.signal.aborted || document.hidden) return;
      if (pending) { dirty = true; return; }
      pending = true;
      let delay = 20_000;
      try {
        const next = await apiRequest<SyncSummary>('/api/market/synchronization', {
          query: { summary: true }, signal: controller.signal, timeoutMs: 6_000,
        });
        if (!controller.signal.aborted) {
          setSummary(next);
          setError(null);
          const { enabled, pending: waiting, running, total, ready } = next.progress;
          if (enabled && ready < total && (waiting || running)) delay = 1500;
        }
      } catch {
        if (!controller.signal.aborted) setError('Synchronization status unavailable');
      } finally {
        pending = false;
        if (!controller.signal.aborted && !document.hidden) {
          timer = setTimeout(poll, dirty ? 0 : delay);
          dirty = false;
        }
      }
    };
    const refresh = () => void poll();
    refreshSummary.current = refresh;
    const unsubscribe = portfolioService.subscribeWatchlist(refresh);
    document.addEventListener('visibilitychange', refresh);
    refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
      unsubscribe();
      document.removeEventListener('visibilitychange', refresh);
    };
  }, []);

  useEffect(() => {
    if (!expanded) return;
    const controller = new AbortController();
    let pending = false;
    const refresh = async () => {
      if (pending || document.hidden || controller.signal.aborted) return;
      pending = true;
      try {
        const details = await apiRequest<SyncStatus>('/api/market/synchronization', { signal: controller.signal });
        if (!controller.signal.aborted) setStatus(details);
      } catch {
        if (!controller.signal.aborted) setError('Synchronization details unavailable');
      } finally {
        pending = false;
      }
    };
    refreshDetails.current = () => void refresh();
    const timer = window.setInterval(refresh, 8000);
    void refresh();
    return () => {
      controller.abort();
      clearInterval(timer);
      refreshDetails.current = () => undefined;
    };
  }, [expanded]);

  async function synchronize({ rebuild, series, allIntervals, days, retryFailed }: {
    rebuild?: boolean; series?: MarketSeries; allIntervals?: boolean; days?: number; retryFailed?: boolean;
  } = {}): Promise<void> {
    setSubmitting(true);
    setError(null);
    try {
      await apiRequest('/api/market/synchronization', {
        method: 'POST',
        query: series ? {
          instrument_id: series.instrument_id, interval: allIntervals ? undefined : series.timeframe, rebuild, days,
        } : retryFailed ? { retry_failed: true } : undefined,
      });
      refreshSummary.current();
      refreshDetails.current();
    } catch {
      setError('Could not queue watchlist synchronization');
    } finally {
      setSubmitting(false);
    }
  }

  const progress = summary?.progress;
  const ready = progress?.ready ?? 0;
  const total = progress?.total ?? 0;
  const percent = total ? ready / total * 100 : 0;
  const phase = !summary ? error ?? 'Loading status' : !total ? 'No watchlist instruments'
    : ready === total ? 'Ready' : progress?.rate_limited ? 'Rate limited' : progress?.failed ? 'Retry needed'
      : !progress?.enabled ? 'Paused' : progress?.running ? 'Synchronizing' : 'Queued';
  const active = ['Ready', 'Synchronizing', 'Queued'].includes(phase);
  const selected = status?.series.find((row) => String(row.id) === selectionId);
  const requested = Number(historyDays);
  const validHistory = Number.isInteger(requested) && requested >= 1 && requested <= 3650;
  const count = status?.series.reduce((total, series) => total + series.candle_count, 0) ?? 0;
  return (
    <section aria-label="Market sync" className="panel-surface min-w-0 px-2 py-1 text-xs text-terminal-muted">
      <button type="button" className="flex min-h-6 w-full items-center gap-1.5 text-left"
        aria-expanded={expanded} aria-controls={detailsId} onClick={() => setExpanded(!expanded)}>
        <Icon name={expanded ? 'chevronDown' : 'chevronRight'} size={12} />
        <span>Market sync · {ready}/{total} series ready</span>
        <span className="ml-1 text-2xs">{phase}</span>
        <span className="num ml-auto font-medium text-terminal-text">{Number(percent.toFixed(2))}%</span>
      </button>
      <WaveProgress completed={ready} total={total} active={active} status={phase} />
      <div id={detailsId} className="tv-analysis-disclosure" data-expanded={expanded} inert={!expanded}>
        <div>
        {status ? <div className="mt-2 border-t border-terminal-border pt-2">
          <div className="flex flex-wrap items-center gap-2">
            <span>{status.watchlist_count} instruments · {count.toLocaleString()} stored bars · {(status.database_bytes / 1_048_576).toFixed(1)} MiB</span>
            <span>· {status.stream.connections} live Binance connections</span>
            <button
              className="rounded border border-terminal-border px-2 py-1 text-terminal-text disabled:opacity-50"
              type="button" disabled={submitting} onClick={() => void synchronize()}
            >
              {submitting ? 'Queuing…' : 'Synchronize watchlist'}
            </button>
            {(progress?.failed || progress?.rate_limited) ? <button type="button" disabled={submitting}
              className="comparison-overlay" onClick={() => void synchronize({ retryFailed: true })}>
              Retry failed series
            </button> : null}
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Select value={selectionId} aria-label="Series to synchronize" placeholder="Select a series"
              className="!min-h-0 !py-1 text-xs" menuMinWidth={205}
              options={status.series.map((row) => ({ value: String(row.id),
                label: `${row.instrument_id.split(':').slice(1).join(':')} · ${row.timeframe}` }))}
              onChange={(event) => setSelectionId(event.target.value)} />
            <button type="button" disabled={!selected || submitting} onClick={() => void synchronize({ series: selected })}
              className="rounded border border-terminal-border px-2 py-1 text-terminal-text disabled:opacity-50">
              Synchronize series
            </button>
            <button type="button" disabled={!selected || submitting} onClick={() => void synchronize({ series: selected, allIntervals: true })}
              className="rounded border border-terminal-border px-2 py-1 text-terminal-text disabled:opacity-50">
              Synchronize instrument
            </button>
            <button type="button" disabled={!selected || submitting} onClick={() => void synchronize({ series: selected, rebuild: true })}
              className="rounded border border-terminal-border px-2 py-1 text-terminal-text disabled:opacity-50">
              Rebuild series
            </button>
          </div>
          {selected && <div className="mt-2 flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1">
              History days
              <input type="number" min="1" max="3650" step="1" value={historyDays}
                onChange={(event) => setHistoryDays(event.target.value)}
                className="w-20 rounded border border-terminal-border bg-terminal-panel px-2 py-1 text-terminal-text" />
            </label>
            <button type="button" disabled={!validHistory || submitting}
              onClick={() => void synchronize({ series: selected, days: requested })}
              className="rounded border border-terminal-border px-2 py-1 text-terminal-text disabled:opacity-50">
              Extend history
            </button>
          </div>}
          <p className="mt-2">
            {progress?.pending ?? 0} pending · {progress?.running ?? 0} active · {progress?.failed ?? 0} failed · {progress?.rate_limited ?? 0} rate limited
          </p>
          <p>{Object.entries(status.metrics.providers).map(([name, provider]) =>
            `${name}: ${provider.requests} requests, ${provider.rate_limits} throttled`).join(' · ')}</p>
          <p>{(status.metrics.candles.downloaded_observations ?? 0).toLocaleString()} provider observations received this run</p>
          {error && <p role="alert" className="mt-1 text-terminal-red">{error}</p>}
          <div className="mt-2 max-h-60 overflow-auto">
            <table className="w-full text-left">
              <thead><tr>
                <th>Instrument</th><th>Interval</th><th>Status</th><th>Bars</th>
                <th>Earliest candle</th><th>Latest close</th><th>Last sync</th>
              </tr></thead>
              <tbody>
                {status.required.map((series) => (
                  <tr key={`${series.instrument_id}:${series.timeframe}`} className="border-t border-terminal-border">
                    <td className="whitespace-nowrap pr-2">{series.instrument_id.split(':').slice(1).join(':')}</td>
                    <td className="pr-2">{series.timeframe}</td>
                    <td className="pr-2" tabIndex={0} data-tooltip={series.last_error ?? series.provider_id}>
                      {series.status}{series.history_available && series.freshness === 'stale' ? ' · cached' : ''}
                    </td>
                    <td className="pr-2">{(series.candle_count ?? 0).toLocaleString()}</td>
                    <td className="whitespace-nowrap pr-2">{iso(series.earliest_candle)}</td>
                    <td className="whitespace-nowrap pr-2">{iso(series.latest_completed_close)}</td>
                    <td className="whitespace-nowrap">{series.last_success ? new Date(series.last_success).toLocaleString() : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div> : <p role="status" className="py-2">{error ?? 'Loading synchronization details'}</p>}
        </div>
      </div>
    </section>
  );
}
