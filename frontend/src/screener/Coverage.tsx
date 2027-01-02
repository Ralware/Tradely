import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ChartCandlestick, Copy, Download, RefreshCw, TriangleAlert } from 'lucide-react';
import { Dialog } from '../components/common/Dialog';
import { instrumentPath } from '../utils/navigation';
import { compactTimeframe as tf } from '../utils/timeframes';
import { Select } from './Builder';
import { download } from './Results';
import { statistics, type Diagnostic } from './diagnostics';
import type { Row } from './scan';
import { registry } from './registry';
import { rules, type Query } from './query';

interface Props {
  rows: Row[];
  q: Query;
  requested: number;
  running: boolean;
  elapsed: number;
  retry: (id?: string) => void;
}

const pretty = (category: string) => category === 'All categories' ? category
  : category[0] + category.slice(1).replaceAll('_', ' ').toLowerCase();

export function Coverage({ rows, requested, running, elapsed, retry, q }: Props) {
  const [open, show] = useState(false);
  const [category, choose] = useState('All categories'), [venue, exchange] = useState('All exchanges');
  const [frame, interval] = useState('All timeframes'), [notice, setNotice] = useState('');
  const stats = statistics(rows, requested);
  const entries = rows.flatMap(row => row.diagnostics);
  const filtered = entries.filter(e => (category === 'All categories' || category === e.category)
    && (venue === 'All exchanges' || venue === e.exchange) && (frame === 'All timeframes' || frame === e.frame));
  const eligible = new Set(entries.filter(d => d.recoverable).map(d => d.instrument));
  const conditions = new Map(rules(q.root).map(r => [r.id, registry.get(r.feature)!.name]));
  const byId = new Map(rows.map(r => [r.item.instrument_id, r]));
  const report = (d: Diagnostic) => ({ ...d, conditionName: d.condition && conditions.get(d.condition),
    lastAttemptUTC: new Date(d.lastAttempt).toISOString() });
  async function copy(d: Diagnostic) {
    try {
      await navigator.clipboard.writeText(JSON.stringify(report(d), null, 2));
      setNotice('Copied details for ' + d.symbol);
    } catch { setNotice('Clipboard unavailable. Use Export diagnostics.'); }
  }
  const retryButton = <button disabled={running || !eligible.size} onClick={() => retry()}
    title={eligible.size ? 'Retry recoverable failures only' : 'No recoverable failures'}>
    <RefreshCw />Retry failed{eligible.size ? ' · ' + eligible.size : ''}</button>;
  return <>
    <div className="sc-coverage" role="status">
      <div className="sc-line">
        <strong>{stats.coverage}% coverage</strong>
        <span>{requested} requested · {stats.attempted} attempted · {stats.evaluated} scanned successfully</span>
        {!!stats.errors && <button className="sc-problems" onClick={() => show(true)}>
          <TriangleAlert />{stats.errors} with errors</button>}
        {!!stats.errors && retryButton}
        <small className="sc-right">{elapsed > 0 && (elapsed / 1000).toFixed(2) + ' s elapsed'}</small>
      </div>
      <div className="sc-totals">
        <span><b>{stats.matched}</b> matched</span>
        <span>{stats.nonMatches} non-matching</span>
        <span>{stats.partial} partially evaluated</span>
        <span>{stats.failed} failed</span>
        <span>{stats.skipped} skipped</span>
        <span>{stats.cancelled} cancelled</span>
        <span>{stats.conditions} unavailable conditions across {stats.unavailable} listings</span>
      </div>
    </div>
    {open && <Dialog title="Scan diagnostics" onClose={() => show(false)}>
      <div className="sc sc-diagnostics">
        <div className="sc-line sc-diag-actions">
          <strong>{stats.evaluated} of {requested} evaluated · {stats.coverage}% coverage</strong>
          <div className="sc-right sc-line">{retryButton}
            <button disabled={!filtered.length} onClick={() => download('screener-diagnostics.json',
              JSON.stringify({ statistics: stats, durationMs: elapsed, failures: filtered.map(report) }, null, 2))}>
              <Download />Export diagnostics</button></div>
        </div>
        <div className="sc-line sc-diag-filters">
          <Select label="Diagnostic category" value={category} change={choose} format={pretty}
            options={['All categories', ...new Set(entries.map(d => d.category))]} />
          <Select label="Diagnostic exchange" value={venue} change={exchange}
            options={['All exchanges', ...new Set(entries.map(d => d.exchange))]} />
          <Select label="Diagnostic timeframe" value={frame} change={interval}
            format={f => f === 'All timeframes' ? f : tf(f)}
            options={['All timeframes', ...new Set(entries.map(d => d.frame))]} />
          <small className="sc-right">{filtered.length} of {entries.length} issues</small>
        </div>
        {notice && <p role="status">{notice}</p>}
        {!filtered.length && <p>{running ? 'Retrying…' : entries.length ? 'No issues match these filters.' : 'All issues resolved.'}</p>}
        {filtered.map((d, i) => {
          const row = byId.get(d.instrument)!;
          return <section key={d.instrument + d.frame + i}>
            <div className="sc-line">
              <b>{d.symbol}</b><small>{d.exchange} · {tf(d.frame)}</small>
              <span className="sc-problems">{pretty(d.category)}</span>
              <small>{d.stage}{d.condition ? ' · ' + conditions.get(d.condition) : ''}</small>
              <div className="sc-right sc-line">
                <button disabled={running || !eligible.has(d.instrument)} onClick={() => retry(d.instrument)}
                  aria-label={'Retry ' + d.symbol}><RefreshCw />Retry</button>
                <button aria-label={'Copy ' + d.symbol + ' error details'} title="Copy error details" onClick={() => void copy(d)}><Copy /></button>
                <Link to={instrumentPath(row.item, { workspace: '/superview', interval: d.frame })}
                  state={{ screen: { config: row.config, instrumentId: d.instrument, interval: d.frame } }}>
                  <ChartCandlestick />SuperView</Link>
              </div>
            </div>
            <p>{d.message}</p>
            <small>{d.recoverable ? 'Retry available' : 'No automatic recovery'} · {d.retries} retries · {d.received} candles received
              {' · '}{d.required} minimum · {d.duration} ms{d.http ? ' · HTTP ' + d.http : d.cached ? ' · Cache' : ''}
              {' · '}{new Date(d.lastAttempt).toISOString().replace('T',' ').slice(0,19)} UTC</small>
          </section>;
        })}
      </div>
    </Dialog>}
  </>;
}
