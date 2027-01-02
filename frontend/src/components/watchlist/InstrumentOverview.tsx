import { MarketStatus, marketState, useQuoteFeedIssue } from '../common/MarketStatus';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useSelectedInstrument } from '../../contexts/SelectedInstrumentContext';
import { useChartCandles } from '../../hooks/useChartCandles';
import { analyticsViewStore } from '../../services/analyticsViewStore';
import { formatCompact, formatFixed, formatSignedFixed, formatPercent } from '../../utils/format';
import { pricePrecisionFor } from '../../utils/precision';
import { samePriceBasis } from '../../services/datasetPolicy';
import { dailyObservations, historyReturns } from '../analysis/analysisHistory';
import { useAnalyticsHistory } from '../analysis/useAnalyticsHistory';
import { tone } from './presentation';
import { closingPrices, historyRequest, ranges } from './ranges';
import { StockNewsPreview } from '../analysis/StockNewsPreview';
import { Technicals } from '../analysis/Technicals';
import { OverviewPriceChart } from './OverviewPriceChart';

export function InstrumentOverview({ watchlistControl }: { watchlistControl: ReactNode }) {
  const selected = useSelectedInstrument();
  const { quote, instrument, instrumentId, market, symbol, exchange, currency } = selected;
  const [params, setParams] = useSearchParams();
  const target = params.get('section');
  useEffect(() => {
    if (target !== 'news' && target !== 'technicals') return;
    const frame = requestAnimationFrame(() => document.getElementById(target)?.scrollIntoView());
    return () => cancelAnimationFrame(frame);
  }, [target, instrumentId]);
  const range = ranges.find(([id]) => id === params.get('range'))?.[0] ?? '1d';
  const { interval, days } = historyRequest(range, selected.timeframes.map(option => option.id));
  const enabled = !!instrument && selected.capabilities?.historical_ohlcv !== false;
  const chart = useChartCandles(instrument, interval, days, enabled);
  const daily = useAnalyticsHistory(instrumentId, enabled && interval !== '1d' && selected.timeframes.some(option => option.id === '1d'), 0);
  const observations = useMemo(() => interval === '1d' ? dailyObservations(chart.confirmed) : daily.observations,
    [interval, chart.confirmed, daily.observations]);
  const basis = chart.history?.identity;
  const dailyBasis = daily.history?.dataset_identity;
  const compatible = interval === '1d' || (basis && dailyBasis && samePriceBasis(basis, dailyBasis));
  const latest = chart.forming ?? chart.confirmed.at(-1);
  const returns = useMemo(() => {
    const last = observations.at(-1);
    if (!compatible || !latest || !last || latest.timestamp < last.candle.timestamp) {
      return historyReturns(observations, market);
    }
    const date = latest.timestamp.slice(0, 10);
    const day = Date.parse(date + 'T00:00:00Z');
    const rows = last.date === date ? observations.slice(0, -1) : observations.slice();
    rows.push({ date, day, candle: latest });
    return historyReturns(rows, market);
  }, [compatible, latest, market, observations]);
  const latestDate = latest?.timestamp.slice(0, 10);
  const previousDay = observations.at(observations.at(-1)?.date === latestDate ? -2 : -1);
  const previous = compatible && previousDay && latestDate && previousDay.date < latestDate
    ? previousDay.candle.close : basis?.adjustment_mode === 'unadjusted' ? quote?.previous : null;
  const prices = useMemo(() => closingPrices(chart.confirmed, chart.forming, range, market),
    [chart.confirmed, chart.forming, range, market]);
  useEffect(() => {
    if (instrument && params.has('instrument')) {
      analyticsViewStore.update({ instrumentId, interval, days, overviewRange: range });
    }
  }, [instrument, instrumentId, interval, days, range, params]);

  const rangeChange = (id: typeof range) => id === '1d' ? quote?.changePct : returns.get(id);
  const price = quote?.last ?? prices.at(-1)?.value;
  const digits = pricePrecisionFor(price, chart.history?.priceMetadata ?? instrument);
  const status = quote?.marketStatus ?? chart.marketStatus;
  const issue = useQuoteFeedIssue(instrumentId);
  const stale = quote?.isStale || quote?.freshness === 'stale' || issue === 'stale';
  const timestamp = quote?.last != null ? quote.observationAt : chart.forming?.observed_at ?? chart.confirmed.at(-1)?.expected_close_at;
  const asOf = timestamp && new Date(timestamp);
  const freshness = issue === 'disconnected' ? 'Quote disconnected' : stale ? 'Stale quote' : quote?.last == null
    ? (price == null ? 'Quote unavailable' : chart.forming ? 'Forming candle' : 'Historical close')
    : quote.freshness !== 'live' ? quote.freshness : undefined;
  const unavailable = !enabled || prices.length < 2;
  const loading = selected.loading || (enabled && chart.loading);

  const state = marketState({
    market: chart.marketStatus === 'closed' ? 'closed' : status,
    pending: selected.quoteLoading || (loading && !quote),
    failed: issue === 'disconnected' || chart.feedError || !!chart.error || !!selected.error,
    stale: stale || chart.freshness === 'stale',
    freshness: quote?.last != null ? quote.freshness : chart.forming ? chart.freshness : undefined,
  });
  return <div className="instrument-view" data-target={target}>
    {watchlistControl && <div className="list-opener">{watchlistControl}</div>}
    {symbol && <header>
      <h1>{selected.name || symbol}</h1>
      <div className="listing"><span>{symbol}</span><span>{exchange}</span>
        <MarketStatus state={state} /></div>
      <div className="current-price">
        <span><strong>{formatFixed(price, digits)}</strong> {currency}</span>
        <b data-tone={tone(quote?.change)}>{formatSignedFixed(quote?.change, digits)}</b>
        <b data-tone={tone(quote?.changePct)}>{formatPercent(quote?.changePct, 2, true)}</b>
      </div>
      <div className="quote-time">
        {[asOf && Number.isFinite(asOf.getTime()) && 'As of ' + asOf.toLocaleString(),
          status && 'Market ' + status, freshness].filter(Boolean).join(' · ')}
      </div>
    </header>}
    <div className="overview-plot">
      {unavailable ? <div role="status">{selected.error ?? (loading ? 'Loading price history…'
        : !symbol ? 'Select or add an instrument.' : 'Price history unavailable for this range.')}
        {enabled && !loading && <button onClick={chart.retry}>Retry</button>}</div>
        : <OverviewPriceChart identity={[instrumentId, interval, range].join('/')} prices={prices}
          digits={digits} tone={tone(rangeChange(range))} previous={range === '1d' ? previous : null}
          intraday={interval.endsWith('h') || interval.endsWith('m')}/>}
      {!unavailable && (chart.freshness === 'stale' || chart.error || chart.history?.freshness === 'stale') && <small>Stale history <button onClick={chart.retry}>Retry</button></small>}
    </div>
    {symbol && <div className="history-buttons" role="group" aria-label="Historical range">
      {ranges.map(([id, label]) => {
        const change = rangeChange(id);
        return <button key={id} aria-pressed={range === id} onClick={() => {
          const next = new URLSearchParams(params);
          next.set('range', id);
          setParams(next);
        }}>{label}<span data-tone={tone(change)}>{change != null && Math.abs(change) >= 1000 ? formatCompact(change) + "%" : formatPercent(change)}</span></button>;
      })}
    </div>}
    {instrumentId && !selected.error && <>
      <DeferredSection id="technicals" key={'ratings/' + instrumentId}>
        {instrument && <Technicals/>}
      </DeferredSection>
      <DeferredSection id="news" key={'news/' + instrumentId}>
        {instrument && <StockNewsPreview instrument={instrument}/>}
      </DeferredSection>
    </>}
  </div>;
}

// Reserve space while a new listing resolves so scrolling to the tables or
// news does not jump back to the chart when the previous data is cleared.
function DeferredSection({ id, children }: { id: 'technicals' | 'news'; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        setVisible(true);
        observer.disconnect();
      }
    }, { rootMargin: '120px' });
    observer.observe(ref.current!);
    return () => observer.disconnect();
  }, []);
  return <div ref={ref} id={id} className="instrument-block">
    {visible ? children : null}
  </div>;
}
