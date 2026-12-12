import { useMemo } from 'react';
import type { SelectedQuote } from '../../contexts/SelectedInstrumentContext';
import type { CandlesResponse, Market } from '../../types/api';
import { formatCompact, formatDateTime, formatNumber, formatPercent, toneForNumber } from '../../utils/format';
import { historyReturns, PERFORMANCE_WINDOWS } from './analysisHistory';
import type { DailyObservation } from './analysisHistory';

export function basisLabel(history: CandlesResponse | undefined): string {
  if (history?.dataset_identity?.price_basis_status === 'incomplete') return 'Price basis incomplete';
  return history?.adjustment_status === 'adjusted' ? 'Adjusted prices'
    : history?.adjustment_status === 'unadjusted' ? 'Unadjusted prices' : 'Adjustment status unavailable';
}

export function PerformanceSection({
  observations, market, quote, spot, history, loading, error, retry,
}: {
  observations: DailyObservation[];
  market: Market;
  quote: SelectedQuote | null;
  spot?: SpotMetrics;
  history?: CandlesResponse;
  loading: boolean;
  error?: string;
  retry: () => void;
}) {
  const values = useMemo(() => historyReturns(observations, market), [observations, market]);
  const prior = observations.at(-2)?.candle.close;
  const last = observations.at(-1)?.candle.close;
  const sessionReturn = last && prior ? (last / prior - 1) * 100 : null;
  const metrics = [
    { id: 'session', label: market === 'crypto' ? '24 hours' : 'Last session',
      value: market === 'crypto' ? spot?.change_pct ?? quote?.changePct ?? null : sessionReturn },
    ...PERFORMANCE_WINDOWS.map(([id, label]) => ({ id, label, value: values.get(id) ?? null })),
  ];
  return (
    <section className="analytics-section" aria-labelledby="analytics-performance">
      <header className="analytics-section-heading">
        <h2 id="analytics-performance">Performance</h2>
        {history && <span>{basisLabel(history)} · {history.source}</span>}
      </header>
      <dl className="analytics-performance-grid">
        {metrics.map(({ id, label, value }) => <div key={id} className="analytics-performance-metric">
          <dt>{label}</dt><dd className="num" data-tone={toneForNumber(value)}>{formatPercent(value, 2, true)}</dd>
        </div>)}
      </dl>
      <div className="analytics-section-note">
        {loading ? 'Loading completed daily history…' : error ? <>
          {error} <button className="underline" type="button" onClick={retry}>Retry</button>
        </> : <>
          {market === 'crypto' ? '24 hours uses the provider’s rolling spot change. Longer periods use completed UTC daily closes.'
            : 'Returns use completed trading-session closes and exclude dividends.'}
          {history?.is_stale && ' Daily history is stale.'}
          {!spot && quote?.isStale && market === 'crypto' && ' The rolling quote is stale.'}
        </>}
      </div>
    </section>
  );
}

export interface SpotMetrics {
  provider: string;
  observed_at: string;
  high: number | null;
  low: number | null;
  volume: number | null;
  quote_volume: number | null;
  reference_price: number | null;
  change_pct: number | null;
}

export function KeyMarketData({
  market, observations, quote, last, digits, currency, asset, spot,
}: {
  market: Market;
  observations: DailyObservation[];
  quote: SelectedQuote | null;
  last: number | null;
  digits: number;
  currency: string;
  asset?: string | null;
  spot?: SpotMetrics;
}) {
  const latest = observations.at(-1);
  const dailyMetrics = useMemo(() => {
    if (!latest) return null;
    const cutoff = latest.day - 364 * 86_400_000;
    const window = observations.filter(row => row.day >= cutoff);
    const windowAvailable = observations[0].day <= cutoff && window.length >= 220;
    const volume = observations.slice(-20).flatMap(row => row.candle.volume === null ? [] : [row.candle.volume]);
    return {
      high: windowAvailable ? Math.max(...window.map(row => row.candle.high)) : null,
      low: windowAvailable ? Math.min(...window.map(row => row.candle.low)) : null,
      volume: volume.length === 20 ? volume.reduce((sum, sample) => sum + sample, 0) / volume.length : null,
    };
  }, [observations, latest]);
  const price = (value: number | undefined | null) => formatNumber(value, digits);
  const pairs = market === 'crypto' ? [
    ['Last price', last === null ? '—' : price(last) + ' ' + currency],
    ['24h reference price', price(spot?.reference_price)],
    ['24h high', price(spot?.high)],
    ['24h low', price(spot?.low)],
    ['24h trading volume', formatCompact(spot?.volume) + (spot?.volume != null && asset ? ' ' + asset : '')],
    ['24h quote volume', formatCompact(spot?.quote_volume) + (spot?.quote_volume != null ? ' ' + currency : '')],
  ] : [
    ['Last price', last === null ? '—' : price(last) + ' ' + currency],
    ['Previous close', price(quote?.previous)],
    ['Last completed session open', price(latest?.candle.open)],
    [quote?.high != null ? 'Session high' : 'Last completed session high', price(quote?.high ?? latest?.candle.high)],
    [quote?.low != null ? 'Session low' : 'Last completed session low', price(quote?.low ?? latest?.candle.low)],
    ['52-week high', price(quote?.yearHigh ?? dailyMetrics?.high)],
    ['52-week low', price(quote?.yearLow ?? dailyMetrics?.low)],
    [quote?.volume != null ? 'Session volume' : 'Last completed session volume', formatCompact(quote?.volume ?? latest?.candle.volume)],
    ['20-session average volume', formatCompact(dailyMetrics?.volume)],
  ];
  return <section className="analytics-section" aria-labelledby="analytics-key-data">
    <header className="analytics-section-heading"><h2 id="analytics-key-data">Key market data</h2>
      <span>{market === 'crypto' ? spot && <>{spot.provider} · <time dateTime={spot.observed_at}>{formatDateTime(spot.observed_at)}</time></> : quote?.source}</span></header>
    <dl className="analytics-stat-grid">
      {pairs.map(([label, value]) => <div key={label}><dt>{label}</dt><dd className="num">{value}</dd></div>)}
    </dl>
  </section>;
}
