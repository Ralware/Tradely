import { useEffect, useState } from 'react';
import { apiRequest } from '../../services/api';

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
}

interface SyncStatus {
  watchlist_count: number;
  series: MarketSeries[];
  database_bytes: number;
  queue: { queue_counts?: Record<string, number>; jobs?: Record<string, number> };
  stream: { connections: number; last_event_at: string | null };
}

const iso = (timestamp: number | null) => timestamp === null ? '—' : new Date(timestamp).toLocaleString();

export function MarketSyncStatus() {
  const [status, setStatus] = useState<SyncStatus | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [selectionId, setSelectionId] = useState('');
  const [historyDays, setHistoryDays] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let pending = false;
    const poll = async () => {
      if (pending || document.hidden) return;
      pending = true;
      try {
        const payload = await apiRequest<SyncStatus>('/api/market/synchronization', { signal: controller.signal });
        if (!controller.signal.aborted) setStatus(payload);
      } catch {
        if (!controller.signal.aborted) setError('Synchronization status unavailable');
      } finally {
        pending = false;
      }
    };
    void poll();
    const timer = window.setInterval(poll, expanded ? 5000 : 20_000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [expanded]);

  async function synchronize({ rebuild, series, allIntervals, days }: {
    rebuild?: boolean; series?: MarketSeries; allIntervals?: boolean; days?: number;
  } = {}): Promise<void> {
    setSubmitting(true);
    setError(null);
    try {
      await apiRequest('/api/market/synchronization', {
        method: 'POST',
        query: series ? {
          instrument_id: series.instrument_id, interval: allIntervals ? undefined : series.timeframe, rebuild, days,
        } : undefined,
      });
      setStatus(await apiRequest<SyncStatus>('/api/market/synchronization'));
    } catch {
      setError('Could not queue watchlist synchronization');
    } finally {
      setSubmitting(false);
    }
  }

  if (!status) return error ? <p role="status" className="text-2xs text-terminal-muted">{error}</p> : null;
  const ready = status.series.filter((series) => series.last_success && !series.last_error).length;
  const failed = status.series.filter((series) => series.last_error).length;
  const selected = status.series.find((row) => String(row.id) === selectionId);
  const requested = Number(historyDays);
  const validHistory = Number.isInteger(requested) && requested >= 1 && requested <= 3650;
  const count = status.series.reduce((total, series) => total + series.candle_count, 0);
  return (
    <details
      className="panel-surface min-w-0 px-3 py-1.5 text-xs text-terminal-muted"
      onToggle={(event) => setExpanded(event.currentTarget.open)}
    >
      <summary className="cursor-pointer">
        Market sync · {ready}/{status.series.length} series ready
        {failed > 0 && <span> · {failed} need attention</span>}
      </summary>
      {expanded && (
        <div className="mt-2">
          <div className="flex flex-wrap items-center gap-2">
            <span>{status.watchlist_count} instruments · {count.toLocaleString()} stored bars · {(status.database_bytes / 1_048_576).toFixed(1)} MiB</span>
            <span>· {status.stream.connections} live Binance connections</span>
            <button
              className="rounded border border-terminal-border px-2 py-1 text-terminal-text disabled:opacity-50"
              type="button" disabled={submitting} onClick={() => void synchronize()}
            >
              {submitting ? 'Queuing…' : 'Synchronize watchlist'}
            </button>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <select value={selectionId} onChange={(event) => setSelectionId(event.target.value)}
              aria-label="Series to synchronize" className="rounded border border-terminal-border bg-terminal-panel px-2 py-1">
              <option value="">Select a series</option>
              {status.series.map((row) => (
                <option key={row.id} value={row.id}>{row.instrument_id.split(':').slice(1).join(':')} · {row.timeframe}</option>
              ))}
            </select>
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
          {error && <p role="alert" className="mt-1 text-terminal-red">{error}</p>}
          <div className="mt-2 max-h-60 overflow-auto">
            <table className="w-full text-left">
              <thead><tr>
                <th>Instrument</th><th>Interval</th><th>Status</th><th>Bars</th>
                <th>Earliest candle</th><th>Latest close</th><th>Last sync</th>
              </tr></thead>
              <tbody>
                {status.series.map((series) => (
                  <tr key={series.id} className="border-t border-terminal-border">
                    <td className="whitespace-nowrap pr-2">{series.instrument_id.split(':').slice(1).join(':')}</td>
                    <td className="pr-2">{series.timeframe}</td>
                    <td className="pr-2" title={series.last_error ?? series.provider_id}>
                      {series.last_error ? (/rate limit|cooldown/i.test(series.last_error) ? 'RATE LIMITED' : 'RETRY NEEDED')
                        : series.last_success ? 'READY' : 'SYNCHRONIZING'}
                    </td>
                    <td className="pr-2">{series.candle_count.toLocaleString()}</td>
                    <td className="whitespace-nowrap pr-2">{iso(series.earliest_candle)}</td>
                    <td className="whitespace-nowrap pr-2">{iso(series.latest_completed_close)}</td>
                    <td className="whitespace-nowrap">{series.last_success ? new Date(series.last_success).toLocaleString() : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </details>
  );
}
