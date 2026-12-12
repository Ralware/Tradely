import { useEffect, useMemo, useState } from 'react';
import { apiRequest } from '../../services/api';
import { formatCompact, formatDateTime, formatNumber, formatPercent } from '../../utils/format';
import { Button } from '../common/Button';
import { Select } from '../common/Select';
import { ErrorState, LoadingPanel } from '../common/States';
import { ComparisonPlot } from './AnalyticsComparisons';
import type { SpotMetrics } from './AnalyticsOverview';

interface Sample { observed_at: string }
interface InterestRow extends Sample { notional: number | null; quantity: number | null }
interface FundingRow extends Sample { rate: number | null }
interface RatioRow extends Sample { ratio: number | null }
interface TakerRow extends Sample { buy: number | null; sell: number | null }

type FuturesResponse = { status: 'unmapped' } | {
  status: 'available';
  provider: string;
  contract: { symbol: string; base: string; quote: string; type: 'perpetual' };
  mark: (Sample & { price: number | null; funding_rate: number | null }) | null;
  interest: (Sample & { quantity: number | null }) | null;
  volume: (Sample & { base_volume: number | null; quote_volume: number | null }) | null;
  open_interest_history: InterestRow[];
  funding_history: FundingRow[];
  account_ratios: RatioRow[];
  top_position_ratios: RatioRow[];
  taker_volume: TakerRow[];
  unavailable: string[];
};

const HISTORY_OPTIONS = [
  { value: 'interest', label: 'Open interest' }, { value: 'funding', label: 'Settled funding' },
  { value: 'accounts', label: 'Long/short accounts' }, { value: 'position', label: 'Top-trader positions' },
  { value: 'taker', label: 'Taker volume' },
];

export function useSpotMetrics(instrumentId: string) {
  const [state, setState] = useState<{ id: string; data: SpotMetrics }>();
  useEffect(() => {
    if (!instrumentId) return;
    const controller = new AbortController();
    void apiRequest<SpotMetrics>('/api/market/spot-statistics', {
      query: { instrument_id: instrumentId }, signal: controller.signal,
    }).then(data => {
      if (!controller.signal.aborted) setState({ id: instrumentId, data });
    }).catch(() => undefined);
    return () => controller.abort();
  }, [instrumentId]);
  return state?.id === instrumentId ? state.data : undefined;
}

const rate = (value: number | null | undefined) => formatPercent(value == null ? null : 100 * value, 4, true);
const withUnit = (value: number | null | undefined, unit: string) => value == null ? '—' : formatCompact(value) + ' ' + unit;

export function AnalyticsDerivatives({ instrumentId }: { instrumentId: string }) {
  const [result, setResult] = useState<FuturesResponse>();
  const [error, setError] = useState(false);
  const [retry, setRetry] = useState(0);
  const [mode, setMode] = useState('interest');
  useEffect(() => {
    const controller = new AbortController();
    void apiRequest<FuturesResponse>('/api/market/associated-perpetual', {
      query: { instrument_id: instrumentId }, signal: controller.signal, timeoutMs: 40_000,
    }).then(data => {
      if (!controller.signal.aborted) setResult(data);
    }).catch(() => {
      if (!controller.signal.aborted) setError(true);
    });
    return () => controller.abort();
  }, [instrumentId, retry]);

  function refresh() {
    setError(false);
    setResult(undefined);
    setRetry(value => value + 1);
  }

  const available = result?.status === 'available' ? result : undefined;
  const interest = available?.open_interest_history;
  const value = available?.contract.quote;
  const series = useMemo(() => {
    const days = new Map<string, number>();
    interest?.forEach(row => {
      if (row.notional != null) days.set(row.observed_at.slice(0, 10), row.notional);
    });
    const rows = [...days].map(([date, notional]) => {
      const [year, month, day] = date.split('-').map(Number);
      return { time: { year, month, day }, value: notional };
    });
    return rows.length > 1 ? [{ name: 'Open interest · ' + value, rows }] : [];
  }, [interest, value]);

  const stats = available && [
    ['Mark price', available.mark?.price == null ? '—' : formatNumber(available.mark.price, 8) + ' ' + available.contract.quote, available.mark?.observed_at],
    ['Funding rate', rate(available.mark?.funding_rate), available.mark?.observed_at],
    ['Open interest', withUnit(available.interest?.quantity, available.contract.base), available.interest?.observed_at],
    ['24h futures volume', withUnit(available.volume?.base_volume, available.contract.base), available.volume?.observed_at],
    ['24h futures quote volume', withUnit(available.volume?.quote_volume, available.contract.quote), available.volume?.observed_at],
  ];
  const table = available && {
    interest: {
      columns: ['Open interest', 'Notional'],
      rows: available.open_interest_history.map(row => [row.observed_at, withUnit(row.quantity, available.contract.base),
        withUnit(row.notional, available.contract.quote)]),
    },
    funding: { columns: ['Settled funding rate'], rows: available.funding_history.map(row => [row.observed_at, rate(row.rate)]) },
    accounts: { columns: ['Long / short account ratio'], rows: available.account_ratios.map(row => [row.observed_at, formatNumber(row.ratio, 4)]) },
    position: { columns: ['Long / short position ratio'], rows: available.top_position_ratios.map(row => [row.observed_at, formatNumber(row.ratio, 4)]) },
    taker: { columns: ['Taker buy volume', 'Taker sell volume'], rows: available.taker_volume.map(row => [
      row.observed_at, withUnit(row.buy, available.contract.base), withUnit(row.sell, available.contract.base)]) },
  }[mode];

  return <section className="analytics-section" aria-labelledby="analytics-derivatives">
    <header className="analytics-section-heading">
      <div><h2 id="analytics-derivatives">Associated perpetual</h2>
        {available && <p className="analytics-section-note">{available.contract.symbol} perpetual · {available.provider}</p>}
      </div>
      {result && <Button size="sm" icon="refresh" onClick={refresh}>Refresh futures</Button>}
    </header>
    {error ? <ErrorState message="The Binance futures feed is unavailable." onRetry={refresh} /> : !result ?
      <LoadingPanel label="Checking the matching Binance perpetual" rows={3} /> : result.status === 'unmapped' ?
      <p className="analytics-section-note">No active Binance USDⓈ-M perpetual matches this spot listing’s base and quote assets.</p> : <>
        <dl className="analytics-stat-grid">{stats?.map(([label, number, observedAt]) =>
          <div key={label}><dt>{label}</dt><dd className="num">{number}
            {observedAt && <small><time dateTime={observedAt}>{formatDateTime(observedAt)}</time></small>}
          </dd></div>)}</dl>
        <div className="analytics-section-heading analytics-seasonal-controls">
          <h3 className="analytics-subheading">Exchange history</h3>
          <Select aria-label="Futures historical metric" options={HISTORY_OPTIONS} value={mode} onChange={event => setMode(event.target.value)} />
        </div>
        {mode === 'interest' && series.length > 0 && <ComparisonPlot series={series} label="Daily Binance futures open interest notional" format="compact" />}
        {table?.rows.length ? <div className="analytics-table-scroll analytics-futures-table" tabIndex={0} aria-label="Futures exchange observations">
          <table className="analytics-data-table num">
            <thead><tr><th scope="col">Timestamp</th>{table.columns.map(column => <th key={column} scope="col">{column}</th>)}</tr></thead>
            <tbody>{table.rows.slice().reverse().map(([at, ...values]) => <tr key={at}>
              <th scope="row"><time dateTime={at}>{formatDateTime(at)}</time></th>
              {values.map((display, index) => <td key={table.columns[index]}>{display}</td>)}
            </tr>)}</tbody>
          </table>
        </div> : <p className="analytics-section-note">No observations were available from this endpoint.</p>}
        {result.unavailable.length > 0 && <p className="analytics-section-note" role="status">
          Binance did not return {result.unavailable.join(', ')}.
        </p>}
        <p className="analytics-section-note">Figures cover this Binance perpetual contract. Daily endpoints return up to 30 recent observations. Funding history contains up to 30 settlement events.</p>
      </>}
  </section>;
}
