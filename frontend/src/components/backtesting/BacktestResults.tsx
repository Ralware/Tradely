import { ChartColumn, History, Settings2, Download, ChartNoAxesCombined } from 'lucide-react';
import { lazy, memo, useEffect, useMemo, useRef, useState } from 'react';
import type { BacktestResult } from '../../types/api';
import { buildApiUrl } from '../../services/api';
import { backtestService } from '../../services/backtestService';
import { formatPercent } from '../../utils/format';
import { Button } from '../common/Button';
import { Notice } from '../common/States';
import { Overview, ExperimentStatistics, Assumptions, profitFactor } from './ExperimentStatistics';
import { PeriodReturns, TradePerformance } from './PerformancePlots';
import { available, display } from './performance';
import '../../styles/backtesting.css';
import { TimeSeriesChart } from '../charts/TimeSeriesChart';
import { BacktestDisclosure } from './BacktestDisclosure';

const ExperimentTrades = lazy(() => import('./ExperimentTrades').then(module => ({ default: module.ExperimentTrades })));

function ArchiveActions({ identity, canReproduce }: { identity: string; canReproduce: boolean }) {
  const pending = useRef<AbortController | null>(null);
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => () => pending.current?.abort(), []);

  async function reproduce() {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setStatus('');
    try {
      const verification = await backtestService.reproduce(identity, controller.signal);
      if (!controller.signal.aborted) setStatus(verification.matches
        ? 'Reproduction matched the saved result.'
        : 'Reproduction differed in ' + verification.differences.join(', ') + '.');
    } catch (error) {
      if (!controller.signal.aborted) setStatus(error instanceof Error ? error.message : 'Reproduction failed.');
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return <div>
    <div className="actions">
      <a download href={buildApiUrl('/api/backtests/experiments/' + encodeURIComponent(identity) + '/export')}>
        <Download aria-hidden="true" />Export experiment
      </a>
      <Button type="button" disabled={!canReproduce || busy} onClick={() => void reproduce()}>
        {busy ? 'Reproducing…' : 'Reproduce saved run'}
      </Button>
    </div>
    {!canReproduce && <p>The archive has no original input dataset.</p>}
    {status && <p role="status">{status}</p>}
  </div>;
}

const comparisonMetrics: { label: string; value: (result: BacktestResult) => string }[] = [
  { label: 'Net return', value: result => formatPercent(result.net_return_pct, 2, true) },
  { label: 'Trades', value: result => String(result.trade_count) },
  { label: 'Win rate', value: result => formatPercent(result.win_rate_pct) },
  { label: 'Profit factor', value: profitFactor },
  { label: 'Max drawdown', value: result => formatPercent(result.max_drawdown_pct) },
];

export const BacktestResults = memo(function BacktestResults({ result, comparisons, title, detail }: {
  result: BacktestResult;
  comparisons: BacktestResult[];
  title: string;
  detail?: string;
}) {
  const [range, setRange] = useState<[number, number]>([0, 1]);
  const [scale, setScale] = useState<'currency' | 'return' | 'log'>('currency');
  const [showBenchmark, setShowBenchmark] = useState(true);
  const [cursor] = useState(() => new EventTarget());
  const { points, benchmark, underwater } = useMemo(() => {
    const value = (equity: number) => scale === 'return' ? 100 * (equity / result.initial_capital - 1) : equity;
    return {
      points: result.equity_curve.map(point => ({ timestamp: point.timestamp, value: value(point.equity) })),
      underwater: result.equity_curve.map(point => ({
        timestamp: point.timestamp, value: point.drawdown_pct ?? NaN,
      })),
      benchmark: result.equity_curve.map(point => ({
        timestamp: point.timestamp, value: available(point.benchmark_equity) ? value(point.benchmark_equity) : NaN,
      })),
    };
  }, [result, scale]);
  const hasBenchmark = benchmark.some(point => available(point.value));
  const canLog = result.equity_curve.every(point => point.equity > 0 && (point.benchmark_equity ?? 1) > 0);
  const conditionsDiffer = comparisons.length === 2 && (
    !comparisons[0].comparison_hash || comparisons[0].comparison_hash !== comparisons[1].comparison_hash
  );

  return (
    <div className="bt-results">
      {result.data_quality_warning && <Notice tone="warning">{result.data_quality_warning}</Notice>}
      <section className="backtest-result">
        <div>
          <div>
            <h2>{title}</h2>
            <p>{[result.symbol, result.interval?.toUpperCase(), result.currency ?? 'Native currency',
            result.effective_start && result.effective_end
              ? result.effective_start.slice(0, 10) + ' to ' + result.effective_end.slice(0, 10) + ' UTC'
              : null].filter(Boolean).join(' · ')}</p>
          </div>
        </div>
        <div>
          {detail && <p role="status">{detail}</p>}
          <Overview result={result} />
        </div>
        <div className="bt-section">
          <div className="bt-heading">
            <h3>Equity curve</h3>
            <div role="group" aria-label="Equity scale">
              {([['currency', 'Equity'], ['return', 'Return %'], ['log', 'Log equity']] as const).map(([value, label]) =>
                <Button key={value} aria-pressed={scale === value} disabled={value === 'log' && !canLog}
                  onClick={() => setScale(value)}>{label}</Button>
              )}
            </div>
            {hasBenchmark && (
              <Button aria-pressed={showBenchmark} onClick={() => setShowBenchmark(value => !value)}>
                Buy &amp; hold
              </Button>
            )}
          </div>
          <div>
            <TimeSeriesChart points={points} benchmark={showBenchmark && hasBenchmark ? benchmark : undefined}
              range={range} onRangeChange={setRange} logarithmic={scale === 'log'} intraday={result.interval?.endsWith('h')}
              height={236} cursor={cursor} color="var(--text)" baseline={scale === 'return' ? 0 : result.initial_capital}
              valueFormatter={scale === 'return' ? value => display(value, '%') : value => display(value)}
              ariaLabel="Backtest Equity Curve" />
          </div>
        </div>
        <div className="bt-underwater">
          <div className="bt-heading">
            <h3>Drawdown</h3>
            <span>Maximum <strong data-tone={result.max_drawdown_pct ? 'negative' : undefined}>{display(result.max_drawdown_pct, '%')}</strong></span>
            <small>Longest stretch below peak · {display(result.max_drawdown_days, ' days')}</small>
          </div>
          {underwater.some(point => available(point.value)) ?
            <TimeSeriesChart points={underwater} underwater cursor={cursor} range={range} onRangeChange={setRange}
              intraday={result.interval?.endsWith('h')} height={120} color="var(--down)" baseline={0}
              valueFormatter={value => display(value, '%')} ariaLabel="Backtest drawdown" />
            : <p>Historical drawdown unavailable.</p>}
          {result.compact && <small>Charts connect sampled observations. Hover for recorded values in UTC.</small>}
        </div>
      </section>
      <PeriodReturns result={result} />
      <TradePerformance result={result} />
      <BacktestDisclosure icon={ChartColumn} label="Detailed statistics">
        <ExperimentStatistics result={result} />
      </BacktestDisclosure>
      <BacktestDisclosure icon={History} label={'Trades · ' + result.trade_count}>
        <ExperimentTrades result={result} />
      </BacktestDisclosure>
      <BacktestDisclosure icon={Settings2} label="Execution assumptions &amp; research limitations">
        <Assumptions result={result} />
      </BacktestDisclosure>
      {result.experiment_id && <BacktestDisclosure icon={Settings2} label="Experiment actions">
        <ArchiveActions identity={result.experiment_id} canReproduce={Boolean(result.dataset_id)} />
      </BacktestDisclosure>}
      {comparisons.length > 1 && <section>
        <div><h2><ChartNoAxesCombined aria-hidden="true" />Backtest Comparison</h2></div>
        <div>
          <div role="region" aria-label="Backtest comparison table" tabIndex={0}>
            <table>
              <thead>
                <tr>
                  <th scope="col">Metric</th>
                  {comparisons.map((item, index) => <th key={index} scope="col">
                    {[item.symbol, item.interval?.toUpperCase(), item.variant && 'Variant ' + item.variant,
                    item.effective_start?.slice(0, 10)].filter(Boolean).join(' · ')}
                  </th>)}
                </tr>
              </thead>
              <tbody>
                {comparisonMetrics.map(metric => <tr key={metric.label}>
                  <th scope="row">{metric.label}</th>
                  {comparisons.map((item, index) => <td key={index}>
                    {metric.value(item)}
                  </td>)}
                </tr>)}
              </tbody>
            </table>
          </div>
          {conditionsDiffer && <p>Research conditions are not comparable. The runs used different or unverified conditions.</p>}
        </div>
      </section>}
    </div>
  );
});
