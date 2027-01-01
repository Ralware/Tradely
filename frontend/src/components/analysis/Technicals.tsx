import { RefreshCw } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useSelectedInstrument } from '../../contexts/SelectedInstrumentContext';
import { isCompleteSnapshot, isSnapshotFresh, loadAnalyticsSnapshot } from '../../services/analyticsSnapshotLoader';
import { snapshotStore, type PreparedSnapshot } from '../../services/snapshotStore';
import type { TechnicalCounts, TechnicalRow, TechnicalSummaryResponse } from '../../types/api';
import { TechnicalDistribution } from './TechnicalDistribution';
import { TechnicalTable } from './TechnicalTable';

const intervals = [
  ['1m','1 minute'], ['5m','5 minutes'], ['15m','15 minutes'], ['30m','30 minutes'],
  ['1h','1 hour'], ['2h','2 hours'], ['4h','4 hours'], ['1d','1 day'], ['1wk','1 week'], ['1mo','1 month'],
] as const;

function reconciles(counts: TechnicalCounts, rows: TechnicalRow[]) {
  return counts && counts.total === rows.length && counts.available + counts.unavailable === counts.total
    && counts.available === counts.buy + counts.neutral + counts.sell
    && counts.unavailable === rows.filter(row => row.action === 'Unavailable').length
    && counts.buy === rows.filter(row => row.action === 'Buy').length
    && counts.sell === rows.filter(row => row.action === 'Sell').length
    && counts.neutral === rows.filter(row => row.action === 'Neutral').length;
}

export function verifiedRatings(snapshot: PreparedSnapshot, id: string, interval: string) {
  const data: TechnicalSummaryResponse = snapshot.technical_ratings;
  if (!isCompleteSnapshot(snapshot) || snapshot.interval !== interval || snapshot.provenance.instrument_id !== id
    || data.instrument?.instrument_id !== id || data.interval !== interval
    || data.source_name !== 'TradingView TechnicalRating' || !data.source_version?.startsWith('v3 ')
    || !Array.isArray(data.oscillators) || !Array.isArray(data.moving_averages)
    || !reconciles(data.summary.oscillators, data.oscillators)
    || !reconciles(data.summary.moving_averages, data.moving_averages)
    || !reconciles(data.summary.overall, [...data.oscillators, ...data.moving_averages])) {
    throw new Error('Technical ratings unavailable for this dataset.');
  }
  return data;
}

function Ratings({ id, interval }: { id: string; interval: string }) {
  const [result, setResult] = useState<{ data: TechnicalSummaryResponse; stale: boolean }>();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string>();
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    function commit(payload: PreparedSnapshot) {
      if (signal.aborted) return;
      const data = verifiedRatings(payload, id, interval);
      snapshotStore.setSnapshot(id, interval, payload);
      setResult({ data, stale: !isSnapshotFresh(payload) });
    }
    void loadAnalyticsSnapshot(id, interval, {
      signal, onCached: commit, reuseRecentlyValidated: true,
      forceRefresh: revision > 0, refreshLatest: revision > 0,
    }).then(commit).catch((reason: unknown) => {
      if (!signal.aborted) setError(reason instanceof Error && /insufficient|not enough/i.test(reason.message)
        ? 'Insufficient price history for technical ratings.' : 'Technical ratings unavailable.');
    }).finally(() => { if (!signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [id, interval, revision]);

  const data = result?.data;
  const message = error ? data ? 'Refresh failed · Cached ratings' : error
    : loading ? data ? 'Refreshing · Cached ratings' : 'Loading technical ratings…'
    : result?.stale ? 'Stale ratings' : '';
  return <>
    <div className="rating-status" aria-busy={loading}>
      <span role="status">{message}{data && message && ' · '}{data && new Date(data.as_of).toLocaleString()}</span>
      <button disabled={loading} onClick={() => {
        setError(undefined);
        setLoading(true);
        setRevision(value => value + 1);
      }}><RefreshCw aria-hidden="true" />Refresh</button>
    </div>
    {data && (data.summary.overall.available ? <>
      <TechnicalDistribution summary={data.summary}/>
      <div className="rating-tables">
        <TechnicalTable title="Oscillators" rows={data.oscillators} summary={data.summary.oscillators}/>
        <TechnicalTable title="Moving Averages" rows={data.moving_averages} summary={data.summary.moving_averages}/>
      </div>
    </> : <p role="status">Insufficient price history for technical ratings.</p>)}
  </>;
}

export function Technicals() {
  const selected = useSelectedInstrument();
  const [params, setParams] = useSearchParams();
  const choices = intervals.filter(([id]) => selected.timeframes.some(option => option.id === id));
  const legacy = params.has('interval') ? selected.interval : '1d';
  const requested = params.get('technicalInterval');
  const interval = choices.find(([id]) => id === requested)?.[0]
    ?? choices.find(([id]) => id === legacy)?.[0] ?? choices[0]?.[0];
  if (!choices.length || selected.capabilities?.technicals === false || selected.capabilities?.historical_ohlcv === false) return <p role="status">Technicals unavailable for this instrument.</p>;
  return <section className="instrument-technicals" data-interval={interval} aria-label="Technical analysis">
    <h2>Technicals <small>{selected.symbol}</small></h2>
    <div className="rating-intervals" aria-label="Technical timeframe">
      {choices.map(([id,label]) => <button key={id} aria-pressed={interval === id} onClick={() => {
        const next = new URLSearchParams(params);
        next.set('technicalInterval', id);
        setParams(next);
      }}>{label}</button>)}
    </div>
    <Ratings key={selected.instrumentId + '/' + interval} id={selected.instrumentId} interval={interval}/>
  </section>;
}
