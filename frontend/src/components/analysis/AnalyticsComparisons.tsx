import { ColorType, LineSeries, LineStyle, createChart, type BusinessDay, type LineData } from 'lightweight-charts';
import { useEffect, useMemo, useRef, useState } from 'react';
import { marketService } from '../../services/marketService';
import { isDatasetIdentity } from '../../services/datasetIdentity';
import type { CandlesResponse, Instrument } from '../../types/api';
import { formatCompact, formatNumber } from '../../utils/format';
import { tokens } from '../../styles/theme';
import { InstrumentSearch } from '../instruments/InstrumentSearch';
import { chartThemeOptions, subscribeChartTheme } from '../charts/chartTheme';
import { Icon } from '../common/Icon';
import { Select } from '../common/Select';
import { dailyObservations, pairedCloses, percentChange, returnCorrelation } from './analysisHistory';
import { basisLabel } from './AnalyticsOverview';

const MODES = [
  { value: 'performance', label: 'Normalized performance' },
  { value: 'ratio', label: 'Price ratio' },
  { value: 'spread', label: 'Price spread' },
];
const WINDOWS = [{ value: '90', label: '3 months' }, { value: '180', label: '6 months' }, { value: '365', label: '1 year' }];
const COLORS = [tokens.colors.marketBlue, tokens.colors.amber];

function calendarDay(date: string): BusinessDay {
  const [year, month, day] = date.split('-').map(Number);
  return { year, month, day };
}

type ComparisonSeries = { name: string; rows: LineData<BusinessDay>[] };

export function ComparisonPlot({ series, label, format = 'price' }: {
  series: ComparisonSeries[]; label: string; format?: 'price' | 'percent' | 'compact';
}) {
  const container = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const surface = container.current;
    if (!surface || !series.length) return;
    const chart = createChart(surface, {
      ...chartThemeOptions('panel'),
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: tokens.chart.panel }, textColor: tokens.chart.axisText,
        attributionLogo: true, fontFamily: '-apple-system, BlinkMacSystemFont, "Trebuchet MS", Roboto, Ubuntu, sans-serif', fontSize: 11 },
      grid: { vertLines: { color: tokens.chart.grid }, horzLines: { color: tokens.chart.grid } },
      rightPriceScale: { borderColor: tokens.chart.border },
      timeScale: { borderColor: tokens.chart.border },
      crosshair: {
        vertLine: { color: tokens.chart.crosshair, style: LineStyle.LargeDashed, labelBackgroundColor: tokens.chart.tooltip },
        horzLine: { color: tokens.chart.crosshair, style: LineStyle.LargeDashed, labelBackgroundColor: tokens.chart.tooltip },
      },
    });
    const unsubscribe = subscribeChartTheme(chart, 'panel');
    series.forEach(({ name, rows }, index) => {
      const line = chart.addSeries(LineSeries, {
        color: COLORS[index % COLORS.length],
        lineWidth: 2, title: name, priceLineVisible: false,
        priceFormat: format === 'compact'
          ? { type: 'custom', formatter: formatCompact, minMove: 1 }
          : { type: format, precision: format === 'percent' ? 2 : 4, minMove: format === 'percent' ? 0.01 : 0.0001 },
      });
      line.setData(rows);
    });
    chart.timeScale().fitContent();
    return () => {
      unsubscribe();
      chart.remove();
    };
  }, [series, format]);

  return <div ref={container} className="analytics-compare-chart" role="img" aria-label={label} />;
}

export function AnalyticsComparisons({ instrument, history }: { instrument: Instrument; history?: CandlesResponse }) {
  const [peer, setPeer] = useState<Instrument | null>(null);
  const [peerData, setPeerData] = useState<{ id: string; data?: CandlesResponse; error?: string }>();
  const [mode, setMode] = useState('performance');
  const [days, setDays] = useState('365');
  const [compareError, setCompareError] = useState('');
  const [retry, setRetry] = useState(0);
  const peerId = peer?.instrument_id;
  useEffect(() => {
    if (!peerId) return;
    const controller = new AbortController();
    void marketService.getCandles({ instrumentId: peerId, interval: '1d', days: 365 }, controller.signal)
      .then(data => {
        if (!controller.signal.aborted) setPeerData({ id: peerId, data });
      }).catch(() => {
        if (!controller.signal.aborted) setPeerData({ id: peerId, error: 'Comparable history is unavailable.' });
      });
    return () => controller.abort();
  }, [peerId, retry]);

  const current = peerData?.id === peerId ? peerData : undefined;
  const peerHistory = current?.data;
  const basePolicy = history?.dataset_identity;
  const peerPolicy = peerHistory?.dataset_identity;
  const comparable = history && peerHistory && isDatasetIdentity(basePolicy) && isDatasetIdentity(peerPolicy)
    && basePolicy.price_basis_status === 'verified' && peerPolicy.price_basis_status === 'verified'
    && basePolicy.session_policy === peerPolicy.session_policy && basePolicy.adjustment_mode === peerPolicy.adjustment_mode;
  const pairs = useMemo(() => {
    if (!history || !peerHistory || !comparable) return [];
    const rows = pairedCloses(dailyObservations(history.candles), dailyObservations(peerHistory.candles));
    const end = rows.at(-1);
    const since = end ? Date.parse(end.date) - Number(days) * 86_400_000 : Infinity;
    return rows.filter(row => Date.parse(row.date) >= since);
  }, [history, peerHistory, comparable, days]);
  const correlation = useMemo(() => returnCorrelation(pairs), [pairs]);
  const series = useMemo<ComparisonSeries[]>(() => {
    if (!peer || pairs.length < 2) return [];
    const [first] = pairs;
    const rows = (value: (row: typeof first) => number) => pairs.map(row => ({ time: calendarDay(row.date), value: value(row) }));
    if (mode === 'performance') return [
      { name: instrument.symbol, rows: rows(row => percentChange(row.base, first.base)) },
      { name: peer.symbol, rows: rows(row => percentChange(row.peer, first.peer)) },
    ];
    return [{ name: mode === 'ratio' ? instrument.symbol + ' / ' + peer.symbol : instrument.symbol + ' − ' + peer.symbol,
      rows: rows(row => mode === 'ratio' ? row.base / row.peer : row.base - row.peer) }];
  }, [instrument.symbol, mode, pairs, peer]);

  function choose(candidate: Instrument) {
    if (candidate.instrument_id === instrument.instrument_id) {
      setCompareError('Choose a different instrument to compare.');
    } else if (candidate.market !== instrument.market || candidate.currency !== instrument.currency
      || candidate.asset_type !== instrument.asset_type || candidate.capabilities?.historical_ohlcv === false) {
      setCompareError('Choose a comparable instrument in the same market, asset class and quotation currency.');
    } else {
      setCompareError('');
      setPeer(candidate);
    }
  }

  return (
    <section className="analytics-section" aria-labelledby="analytics-market-comparison">
      <header className="analytics-section-heading"><h2 id="analytics-market-comparison">Compare markets</h2>
        {history && <span>{basisLabel(history)}</span>}</header>
      <div className="analytics-compare-controls">
        <InstrumentSearch clearOnSelect placeholder="Search for a comparable instrument" onSelect={choose} />
        <Select aria-label="Comparison calculation" options={MODES} value={mode} onChange={event => setMode(event.target.value)} />
        <Select aria-label="Comparison window" options={WINDOWS} value={days} onChange={event => setDays(event.target.value)} />
      </div>
      {compareError && <p className="analytics-section-note" role="alert">{compareError}</p>}
      {peer && <div className="analytics-comparison-legend">
        <span>{instrument.symbol}</span><span>{peer.symbol}</span>
        <button type="button" className="analytics-toolbar-action" aria-label="Remove comparable instrument"
          onClick={() => { setPeer(null); setPeerData(undefined); setCompareError(''); }}><Icon name="close" size={14} /></button>
        {pairs.length >= 2 && <span className="num">{pairs.length} matched sessions · Return correlation {formatNumber(correlation, 3)}</span>}
      </div>}
      {peer && !current && <p className="analytics-section-note" role="status">Loading comparable history…</p>}
      {current?.error && <p className="analytics-section-note" role="status">{current.error}{' '}
        <button type="button" className="underline" onClick={() => { setPeerData(undefined); setRetry(value => value + 1); }}>Retry</button>
      </p>}
      {history && peerHistory && !comparable && <p className="analytics-section-note" role="status">The price bases or trading sessions could not be matched.</p>}
      {comparable && pairs.length < 2 && <p className="analytics-section-note">No overlapping completed sessions in this window.</p>}
      {series.length > 0 && <ComparisonPlot series={series} label={MODES.find(item => item.value === mode)?.label ?? 'Comparison chart'} format={mode === 'performance' ? 'percent' : 'price'} />}
      <p className="analytics-section-note">Choose a comparison explicitly. Calculations align completed sessions by date and share the same currency and price basis.</p>
    </section>
  );
}
