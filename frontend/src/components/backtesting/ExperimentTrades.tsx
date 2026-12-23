import { useEffect, useState } from 'react';
import type { BacktestResult, BacktestTrade } from '../../types/api';
import { backtestService } from '../../services/backtestService';
import { buildApiUrl } from '../../services/api';
import { Button } from '../common/Button';
import { DateField } from '../common/DateField';
import { Input, Select } from '../common/Field';
import { TradesTable } from '../tables/TradesTable';
import { ExperimentPriceChart } from './ExperimentPriceChart';

function tickDecimals(tick: number) {
  const [coefficient, exponent = '0'] = tick.toString().split('e');
  return Math.max(0, Math.min(15, (coefficient.split('.')[1]?.length ?? 0) - Number(exponent)));
}

export function ExperimentTrades({ result, onInspectTrade }: {
  result: BacktestResult; onInspectTrade: (trade: BacktestTrade) => void;
}) {
  const [direction, setDirection] = useState('');
  const [outcome, setOutcome] = useState('');
  const [reason, setReason] = useState('');
  const [search, setSearch] = useState('');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [sort, setSort] = useState('entry_time');
  const [descending, setDescending] = useState(false);
  const [selected, setSelected] = useState<BacktestTrade>();
  const [pricesOpen, setPricesOpen] = useState(false);
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<{ key: string; trades: BacktestTrade[]; total: number; exit_reasons: string[] }>();
  const [error, setError] = useState('');
  const identity = result.compact && result.trade_count > 0 ? result.experiment_id : undefined;
  const pricePrecision = result.instrument?.price_precision ?? (
    result.venue_rules?.price_tick ? tickDecimals(result.venue_rules.price_tick) : 8
  );
  const key = JSON.stringify({ offset, direction, outcome, reason, search, start, end, sort, descending });
  useEffect(() => {
    if (!identity) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => void backtestService.trades(identity, JSON.parse(key), controller.signal)
      .then(data => {
        setPage({ key, ...data });
        setError('');
      })
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'Trade page unavailable');
      }), 200);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [identity, key]);
  const select = (trade: BacktestTrade) => {
    setSelected(trade);
    setPricesOpen(true);
    onInspectTrade(trade);
  };
  const trades = page?.key === key ? page.trades : null;
  return <>
    {identity && <div className="mb-2 grid gap-2 sm:grid-cols-3 lg:grid-cols-4">
      <Input label="Search trades" value={search} maxLength={80} placeholder="Direction, date or reason"
        onChange={event => { setSearch(event.target.value); setOffset(0); }} />
      <Select label="Trade direction" value={direction} options={[
        { value: '', label: 'All directions' }, { value: 'LONG', label: 'Long' }, { value: 'SHORT', label: 'Short' },
      ]} onChange={event => { setDirection(event.target.value); setOffset(0); }} />
      <Select label="Trade outcome" value={outcome} options={[
        { value: '', label: 'All outcomes' }, { value: 'win', label: 'Winning' }, { value: 'loss', label: 'Losing' },
        { value: 'even', label: 'Break-even' },
      ]} onChange={event => { setOutcome(event.target.value); setOffset(0); }} />
      <Select label="Exit reason" value={reason} options={[
        { value: '', label: 'All exits' },
        ...(page?.exit_reasons ?? []).map(value => ({ value, label: value.replaceAll('_', ' ') })),
      ]} onChange={event => { setReason(event.target.value); setOffset(0); }} />
      <DateField label="Entry date from (UTC)" value={start}
        onChange={date => { setStart(date); setOffset(0); }} />
      <DateField label="Entry date through (UTC)" value={end}
        onChange={date => { setEnd(date); setOffset(0); }} />
      <Select label="Sort trades by" value={sort} options={[
        { value: 'entry_time', label: 'Entry time' }, { value: 'net_pnl', label: 'Net P&L' },
        { value: 'quantity', label: 'Quantity' }, { value: 'total_costs', label: 'Execution costs' },
      ]} onChange={event => { setSort(event.target.value); setOffset(0); }} />
      <Button type="button" aria-pressed={descending} onClick={() => { setDescending(!descending); setOffset(0); }}>
        {descending ? 'Descending' : 'Ascending'}
      </Button>
      {page?.key === key && <>
        <Button disabled={offset === 0} onClick={() => setOffset(offset - 100)}>Previous</Button>
        <Button disabled={offset + 100 >= page.total} onClick={() => setOffset(offset + 100)}>Next</Button>
        <span className="text-xs text-terminal-muted">{page.total > 0 ? offset + 1 : 0}–{Math.min(offset + 100, page.total)} of {page.total}</span>
      </>}
      {(start || end) && <Button type="button" onClick={() => { setStart(''); setEnd(''); setOffset(0); }}>
        Clear entry dates
      </Button>}
      <a className="self-center text-xs underline" download href={buildApiUrl(`/api/backtests/experiments/${identity}/trades.csv`)}>Export full trade CSV</a>
    </div>}
    {error && <p role="alert">{error}</p>}
    {!identity || trades ? <TradesTable trades={trades ?? result.trades} pricePrecision={pricePrecision} utc
      onSelect={result.dataset_id ? select : undefined} /> : !error && <p role="status">Loading trades…</p>}
    {result.experiment_id && result.dataset_id && <div className="mt-3 space-y-2">
      <Button type="button" aria-expanded={pricesOpen} onClick={() => setPricesOpen(!pricesOpen)}>
        {pricesOpen ? 'Hide saved price chart' : 'Show saved price chart'}
      </Button>
      {pricesOpen && <ExperimentPriceChart identity={result.experiment_id} trade={selected}
        intraday={Boolean(result.interval?.endsWith('h'))} precision={pricePrecision} />}
    </div>}
  </>;
}
