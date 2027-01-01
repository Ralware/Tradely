import { ChevronRight, ChevronLeft, Download, ArrowUpDown } from 'lucide-react';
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

export function ExperimentTrades({ result }: { result: BacktestResult }) {
  const [direction, setDirection] = useState('');
  const [outcome, setOutcome] = useState('');
  const [reason, setReason] = useState('');
  const [search, setSearch] = useState('');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [exitStart, setExitStart] = useState('');
  const [exitEnd, setExitEnd] = useState('');
  const [sort, setSort] = useState('entry_time');
  const [descending, setDescending] = useState(false);
  const [selection, setSelection] = useState<{ key: string; trade: BacktestTrade }>();
  const [pricesOpen, setPricesOpen] = useState(false);
  const [offset, setOffset] = useState(0);
  function resetPage() {
    setSelection(undefined);
    setOffset(0);
  }

  const [page, setPage] = useState<{ key: string; trades: BacktestTrade[]; total: number; exit_reasons: string[] }>();
  const [error, setError] = useState('');
  const identity = result.compact && result.trade_count> 0 ? result.experiment_id : undefined;
  const pricePrecision = result.instrument?.price_precision ?? (
    result.venue_rules?.price_tick ? tickDecimals(result.venue_rules.price_tick) : 8
  );
  const filters = JSON.stringify({ direction, outcome, reason, search, start, end, exit_start: exitStart,
    exit_end: exitEnd, sort, descending });
  const key = JSON.stringify({ ...JSON.parse(filters), offset });
  const selected = selection?.key === filters ? selection.trade : undefined;
  useEffect(() => {
    if (!identity) return;
    const controller = new AbortController();
    const timer = window.setTimeout(() => void backtestService.trades(identity, JSON.parse(key), controller.signal)
      .then(data => {
        if (controller.signal.aborted) return;
        setPage({ key, ...data });
        setError('');
      })
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'Trade page unavailable');
      }), 200);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [identity, key]);
  const select = (trade: BacktestTrade) => {
    setSelection({ key: filters, trade });
    setPricesOpen(true);
  };
  const trades = page?.key === key ? page.trades : null;
  return <>
    {result.venue_rules?.source && <p>
      Venue assumptions from {result.venue_rules.source}
    </p>}
    {identity && <div className="bt-filters">
      <Input type="search" label="Search trades" value={search} maxLength={80} placeholder="Direction, date or reason"
        onChange={event => { setSearch(event.target.value); resetPage(); }} />
      <Select label="Trade direction" value={direction} options={[
        { value: '', label: 'All directions' }, { value: 'LONG', label: 'Long' }, { value: 'SHORT', label: 'Short' },
      ]} onChange={event => { setDirection(event.target.value); resetPage(); }} />
      <Select label="Trade outcome" value={outcome} options={[
        { value: '', label: 'All outcomes' }, { value: 'win', label: 'Winning' }, { value: 'loss', label: 'Losing' },
        { value: 'even', label: 'Break-even' },
      ]} onChange={event => { setOutcome(event.target.value); resetPage(); }} />
      <Select label="Exit reason" value={reason} options={[
        { value: '', label: 'All exits' },
        ...(page?.exit_reasons ?? []).map(value => ({ value, label: value.replaceAll('_', ' ') })),
      ]} onChange={event => { setReason(event.target.value); resetPage(); }} />
      <DateField label="Entry date from (UTC)" value={start}
        onChange={date => { setStart(date); resetPage(); }} />
      <DateField label="Entry date through (UTC)" value={end}
        onChange={date => { setEnd(date); resetPage(); }} />
      <DateField label="Exit date from (UTC)" value={exitStart}
        onChange={date => { setExitStart(date); resetPage(); }} />
      <DateField label="Exit date through (UTC)" value={exitEnd}
        onChange={date => { setExitEnd(date); resetPage(); }} />
      <Select label="Sort trades by" value={sort} options={[
        { value: 'entry_time', label: 'Entry time' }, { value: 'net_pnl', label: 'Net P&L' },
        { value: 'quantity', label: 'Quantity' }, { value: 'total_costs', label: 'Execution costs' },
      ]} onChange={event => { setSort(event.target.value); resetPage(); }} />
      <Button type="button" aria-pressed={descending} onClick={() => { setDescending(!descending); resetPage(); }}>
        <ArrowUpDown aria-hidden="true" />{descending ? 'Descending' : 'Ascending'}
      </Button>
      {page?.key === key && <div className="actions">
        <Button disabled={offset === 0} onClick={() => setOffset(offset - 100)}><ChevronLeft aria-hidden="true" />Previous</Button>
        <Button disabled={offset + 100>= page.total} onClick={() => setOffset(offset + 100)}><ChevronRight aria-hidden="true" />Next</Button>
        <span>{page.total> 0 ? offset + 1 : 0}–{Math.min(offset + 100, page.total)} of {page.total}</span>
      </div>}
      {(start || end || exitStart || exitEnd) && <Button type="button" onClick={() => {
        setStart(''); setEnd(''); setExitStart(''); setExitEnd(''); resetPage();
      }}>
        Clear trade dates
      </Button>}
    </div>}
    {result.experiment_id && <a download
      href={buildApiUrl('/api/backtests/experiments/' + encodeURIComponent(result.experiment_id) + '/trades.csv')}>
      <Download aria-hidden="true" />Export full trade CSV
    </a>}
    {error && <p role="alert">{error}</p>}
    {identity && trades?.length === 0 ? <p role="status">No trades match these filters.</p> :
      !identity || trades ? <TradesTable offset={offset} currency={result.currency} trades={trades ?? result.trades} pricePrecision={pricePrecision} utc
      onSelect={result.dataset_id ? select : undefined} /> : !error && <p role="status">Loading trades…</p>}
    {result.experiment_id && result.dataset_id && <div>
      <Button type="button" aria-expanded={pricesOpen} onClick={() => setPricesOpen(!pricesOpen)}>
        {pricesOpen ? 'Hide saved price chart' : 'Show saved price chart'}
      </Button>
      {pricesOpen && <ExperimentPriceChart identity={result.experiment_id} trade={selected}
        intraday={Boolean(result.interval?.endsWith('h'))} precision={pricePrecision} />}
    </div>}
  </>;
}
