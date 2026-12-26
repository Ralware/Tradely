import { lazy, memo, useEffect, useMemo, useRef, useState } from 'react';
import type { BacktestResult } from '../../types/api';
import { buildApiUrl } from '../../services/api';
import { backtestService } from '../../services/backtestService';
import { formatNumber, formatPercent } from '../../utils/format';
import { Button } from '../common/Button';
import { Notice } from '../common/States';
import { Stat } from '../common/Stat';
import { TimeSeriesChart } from '../charts/TimeSeriesChart';
import { BacktestDisclosure } from './BacktestDisclosure';
import { tokens } from '../../styles/theme';

const ExperimentTrades = lazy(() => import('./ExperimentTrades').then(module => ({ default: module.ExperimentTrades })));
const ExperimentStatistics = lazy(() => import('./ExperimentStatistics').then(module => ({ default: module.ExperimentStatistics })));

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

  return <div className="space-y-2 text-xs">
    <div className="flex flex-wrap items-center gap-3">
      <a className="underline" download href={buildApiUrl('/api/backtests/experiments/' + encodeURIComponent(identity) + '/export')}>
        Export experiment
      </a>
      <Button type="button" disabled={!canReproduce || busy} onClick={() => void reproduce()}>
        {busy ? 'Reproducing…' : 'Reproduce saved run'}
      </Button>
    </div>
    {!canReproduce && <p className="text-terminal-muted">The archive has no original input dataset.</p>}
    {status && <p role="status">{status}</p>}
  </div>;
}

const profitFactor = (result: BacktestResult) =>
  result.profit_factor === 'infinite' ? '∞' : formatNumber(result.profit_factor, 2);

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
  const { points, benchmark } = useMemo(() => {
    const value = (equity: number) => scale === 'return' ? 100 * (equity / result.initial_capital - 1) : equity;
    return {
      points: result.equity_curve.map(point => ({ timestamp: point.timestamp, value: value(point.equity) })),
      benchmark: result.equity_curve.flatMap(point => point.benchmark_equity === undefined ? [] : [
        { timestamp: point.timestamp, value: value(point.benchmark_equity) },
      ]),
    };
  }, [result, scale]);
  const canLog = result.equity_curve.every(point => point.equity > 0 && (point.benchmark_equity ?? 1) > 0);
  const conditionsDiffer = comparisons.length === 2 && (
    !comparisons[0].comparison_hash || comparisons[0].comparison_hash !== comparisons[1].comparison_hash
  );

  return (
    <div className="backtest-results">
      {result.data_quality_warning && <Notice tone="warning">{result.data_quality_warning}</Notice>}
      <section className="backtest-panel">
        <div className="backtest-panel-head">
          <div>
            <h2>{title}</h2>
            <p>{[result.symbol, result.interval?.toUpperCase(),
              result.effective_start && result.effective_end
                ? result.effective_start.slice(0, 10) + ' to ' + result.effective_end.slice(0, 10) + ' UTC'
                : null].filter(Boolean).join(' · ')}</p>
          </div>
        </div>
        <div>
          {detail && <p className="mb-2 px-3 pt-2 text-xs text-terminal-amber" role="status">{detail}</p>}
          <div className="backtest-results-stats">
          <div className="workstation-metric-group">
            <Stat surface={false} label="Net Return" value={formatPercent(result.net_return_pct, 2, true)}
              tone={result.net_return_pct > 0 ? 'positive' : result.net_return_pct < 0 ? 'negative' : 'neutral'} />
            <Stat surface={false} label={result.currency ? 'Net P/L (' + result.currency + ')' : 'Net P/L'}
              value={formatNumber(result.net_profit_loss, 2)} tone={result.net_profit_loss >= 0 ? 'positive' : 'negative'} />
          </div>
          <div className="workstation-metric-group">
            <Stat surface={false} label="Max Drawdown" value={formatPercent(result.max_drawdown_pct)} tone="negative" />
            <Stat surface={false} label="Trades" value={String(result.trade_count)} hint={'Win Rate ' + formatPercent(result.win_rate_pct)} />
            <Stat surface={false} label="Net Profit Factor" value={profitFactor(result)} />
          </div>
          </div>
        </div>
        <div className="backtest-equity-panel">
          <div className="backtest-equity-toolbar">
            <div role="group" aria-label="Equity scale">
              {([['currency', 'Equity'], ['return', 'Return %'], ['log', 'Log equity']] as const).map(([value, label]) =>
                <Button key={value} aria-pressed={scale === value} disabled={value === 'log' && !canLog}
                  onClick={() => setScale(value)}>{label}</Button>
              )}
            </div>
            {benchmark.length > 0 && (
              <Button aria-pressed={showBenchmark} onClick={() => setShowBenchmark(value => !value)}>
                Buy &amp; hold
              </Button>
            )}
          </div>
          <div className="backtest-chart-surface">
            <TimeSeriesChart points={points} benchmark={showBenchmark && benchmark.length ? benchmark : undefined}
              range={range} onRangeChange={setRange} logarithmic={scale === 'log'} intraday={result.interval?.endsWith('h')}
              height={260} color={tokens.colors.marketBlue} baseline={scale === 'return' ? 0 : result.initial_capital}
              minFloor={scale === 'return' ? -100 : 0}
              valueFormatter={scale === 'return' ? value => formatPercent(value) : value => formatNumber(value, 2)}
              ariaLabel="Backtest Equity Curve" />
          </div>
        </div>
      </section>
      <BacktestDisclosure label={'Trades · ' + result.trade_count}>
        <ExperimentTrades result={result} />
      </BacktestDisclosure>
      <BacktestDisclosure label="Detailed statistics">
        <ExperimentStatistics result={result} />
      </BacktestDisclosure>
      {result.experiment_id && <BacktestDisclosure label="Experiment actions">
        <ArchiveActions identity={result.experiment_id} canReproduce={Boolean(result.dataset_id)} />
      </BacktestDisclosure>}
      {comparisons.length > 1 && <section className="backtest-panel">
        <div className="backtest-panel-head"><h2>Backtest Comparison</h2></div>
        <div className="p-3">
        <div className="workstation-ledger-scroll" role="region" aria-label="Backtest comparison table" tabIndex={0}>
          <table className="workstation-table workstation-comparison-table text-left text-2xs">
            <thead>
              <tr>
                <th scope="col">Metric</th>
                {comparisons.map((item, index) => <th key={index} scope="col" className="text-right">
                  {[item.symbol, item.interval?.toUpperCase(), item.variant && 'Variant ' + item.variant,
                    item.effective_start?.slice(0, 10)].filter(Boolean).join(' · ')}
                </th>)}
              </tr>
            </thead>
            <tbody>
              {comparisonMetrics.map(metric => <tr key={metric.label}>
                <th scope="row" className="font-normal text-terminal-muted">{metric.label}</th>
                {comparisons.map((item, index) => <td key={index} className="num text-right text-terminal-text">
                  {metric.value(item)}
                </td>)}
              </tr>)}
            </tbody>
          </table>
        </div>
        {conditionsDiffer && <p className="mt-2 text-2xs text-terminal-amber">Research conditions are not comparable. The runs used different or unverified conditions.</p>}
        </div>
      </section>}
    </div>
  );
});
