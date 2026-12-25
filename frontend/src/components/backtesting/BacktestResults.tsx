import { memo, useMemo, useState } from 'react';
import type { BacktestResult } from '../../types/api';
import { formatNumber, formatPercent } from '../../utils/format';
import { Button } from '../common/Button';
import { Card } from '../common/Card';
import { Notice } from '../common/States';
import { Stat } from '../common/Stat';
import { TimeSeriesChart } from '../charts/TimeSeriesChart';
import tokens from '../../styles/tokens.json';

const profitFactor = (result: BacktestResult) =>
  result.profit_factor === 'infinite' ? '∞' : formatNumber(result.profit_factor, 2);

const comparisonMetrics: { label: string; value: (result: BacktestResult) => string }[] = [
  { label: 'Net return', value: result => formatPercent(result.net_return_pct, 2, true) },
  { label: 'Trades', value: result => String(result.trade_count) },
  { label: 'Win rate', value: result => formatPercent(result.win_rate_pct) },
  { label: 'Profit factor', value: profitFactor },
  { label: 'Max drawdown', value: result => formatPercent(result.max_drawdown_pct) },
];

export const BacktestResults = memo(function BacktestResults({ result, comparisons, previous }: {
  result: BacktestResult;
  comparisons: BacktestResult[];
  previous: boolean;
}) {
  const [range, setRange] = useState<[number, number]>([0, 1]);
  const [scale, setScale] = useState<'currency' | 'return' | 'log'>('currency');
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
    <div className="space-y-3">
      {result.data_quality_warning && <Notice tone="warning">{result.data_quality_warning}</Notice>}
      <Card title={previous ? 'Previous backtest result' : 'Backtest result'}
        subtitle={[result.symbol, result.interval?.toUpperCase(),
          result.effective_start && result.effective_end
            ? result.effective_start.slice(0, 10) + ' to ' + result.effective_end.slice(0, 10) + ' UTC'
            : null].filter(Boolean).join(' · ')}>
        <div className="workstation-metrics">
          <div className="workstation-metric-group workstation-metric-group--highlighted">
            <Stat surface={false} label="Net Return" value={formatPercent(result.net_return_pct, 2, true)}
              tone={result.net_return_pct > 0 ? 'positive' : result.net_return_pct < 0 ? 'negative' : 'neutral'} />
            <Stat surface={false} label={result.currency ? 'Net P/L (' + result.currency + ')' : 'Net P/L'}
              value={formatNumber(result.net_profit_loss, 2)} tone={result.net_profit_loss >= 0 ? 'positive' : 'negative'} />
          </div>
          <div className="workstation-metric-group workstation-metric-group--three">
            <Stat surface={false} label="Max Drawdown" value={formatPercent(result.max_drawdown_pct)} tone="negative" />
            <Stat surface={false} label="Trades" value={String(result.trade_count)} hint={'Win Rate ' + formatPercent(result.win_rate_pct)} />
            <Stat surface={false} label="Net Profit Factor" value={profitFactor(result)} />
          </div>
        </div>
        <div className="mt-3 flex flex-wrap gap-1" role="group" aria-label="Equity scale">
          {([['currency', 'Equity'], ['return', 'Return %'], ['log', 'Log equity']] as const).map(([value, label]) =>
            <Button key={value} aria-pressed={scale === value} disabled={value === 'log' && !canLog}
              onClick={() => setScale(value)}>{label}</Button>
          )}
        </div>
        <TimeSeriesChart points={points} benchmark={benchmark.length ? benchmark : undefined}
          range={range} onRangeChange={setRange} logarithmic={scale === 'log'} intraday={result.interval?.endsWith('h')}
          height={240} color={tokens.colors.marketBlue} baseline={scale === 'return' ? 0 : result.initial_capital}
          valueFormatter={scale === 'return' ? value => formatPercent(value) : value => formatNumber(value, 2)}
          ariaLabel="Backtest Equity Curve" />
      </Card>
      {comparisons.length > 1 && <Card title="Backtest Comparison">
        <div className="workstation-ledger-scroll" role="region" aria-label="Backtest comparison table" tabIndex={0}>
          <table className="workstation-table workstation-comparison-table text-left text-2xs">
            <thead>
              <tr>
                <th scope="col">Metric</th>
                {comparisons.map((item, index) => <th key={index} scope="col" className="text-right">
                  {item.symbol} · {item.interval?.toUpperCase()}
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
        {conditionsDiffer && <p className="mt-2 text-2xs text-terminal-amber">The runs used different or unverified conditions.</p>}
      </Card>}
    </div>
  );
});
