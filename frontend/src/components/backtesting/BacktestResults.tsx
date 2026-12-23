import { memo, useCallback, useMemo, useState } from 'react';
import type { BacktestResult, BacktestTrade } from '../../types/api';
import { formatNumber, formatPercent } from '../../utils/format';
import { STRATEGY_FIELDS } from '../../services/strategyParameters';
import { buildApiUrl } from '../../services/api';
import { Card } from '../common/Card';
import { Button } from '../common/Button';
import { Icon } from '../common/Icon';
import { Notice } from '../common/States';
import { Stat } from '../common/Stat';
import { TimeSeriesChart } from '../charts/TimeSeriesChart';
import type { TimeSeriesPoint } from '../charts/TimeSeriesChart';
import { ExperimentTrades } from './ExperimentTrades';
import { ExperimentStatistics } from './ExperimentStatistics';
import tokens from '../../styles/tokens.json';

const COMPARISON_METRICS: Array<{ label: string; value: (item: BacktestResult) => string }> = [
  { label: 'Net return', value: (item) => formatPercent(item.net_return_pct, 2, true) },
  { label: 'Trades', value: (item) => String(item.trade_count) },
  { label: 'Win rate', value: (item) => formatPercent(item.win_rate_pct) },
  {
    label: 'Profit factor',
    value: (item) => (item.profit_factor === 'infinite' ? '∞' : formatNumber(item.profit_factor, 2)),
  },
  { label: 'Max drawdown', value: (item) => formatPercent(item.max_drawdown_pct) },
];
export const BacktestResults = memo(function BacktestResults({
  result, comparisons, active, previous, reproduction, reproduce, remove,
}: {
  result: BacktestResult;
  comparisons: BacktestResult[];
  active: boolean;
  previous: boolean;
  reproduction: string;
  reproduce: (identity: string) => Promise<void>;
  remove: (identity: string) => Promise<void>;
}) {
  const [tradesOpen, setTradesOpen] = useState(false);
  const [confirmRemoval, setConfirmRemoval] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [archiveError, setArchiveError] = useState('');
  const [range, setRange] = useState<[number, number]>([0, 1]);
  const [scale, setScale] = useState<'currency' | 'return' | 'log'>('currency');
  const baseline = scale === 'return' ? 0 : result.initial_capital;
  const visualValue = useCallback((value: number) => scale === 'return'
    ? 100 * (value / result.initial_capital - 1) : value, [scale, result.initial_capital]);
  const equityPoints: TimeSeriesPoint[] = useMemo(
    () =>
      result.equity_curve.map((point) => ({
        timestamp: point.timestamp,
        value: visualValue(point.equity),
      })),
    [result, visualValue],
  );
  const benchmarkPoints = useMemo(() => result.equity_curve.flatMap(point =>
    point.benchmark_equity === undefined ? [] : [{ timestamp: point.timestamp, value: visualValue(point.benchmark_equity) }]), [result, visualValue]);
  const [chartCursor] = useState(() => new EventTarget());
  const intraday = result.interval?.endsWith('h');
  const canLog = result.equity_curve.every(point => point.equity > 0 && (point.benchmark_equity ?? 1) > 0);
  const inspectTrade = useCallback((trade: BacktestTrade) => {
    const first = Date.parse(result.equity_curve[0]?.timestamp ?? '');
    const last = Date.parse(result.equity_curve.at(-1)?.timestamp ?? '');
    const fraction = (Date.parse(trade.entry_time) - first) / (last - first);
    if (!Number.isFinite(fraction)) return;
    const start = Math.min(.8, Math.max(0, fraction - .1));
    setRange([start, start + .2]);
  }, [result]);

  // Visualisation only: the underwater curve is derived from equity points the
  // backend already returned. The headline figure is backend max_drawdown_pct.
  const drawdownPoints: TimeSeriesPoint[] = useMemo(() => {
    let peak = Number.NEGATIVE_INFINITY;
    return result.equity_curve.map((point) => {
      peak = Math.max(peak, point.equity);
      const drawdown = peak > 0 ? ((point.equity - peak) / peak) * 100 : 0;
      return { timestamp: point.timestamp, value: point.drawdown_pct ?? drawdown };
    });
  }, [result]);

  const profitFactor = result.profit_factor === 'infinite' ? '∞' : formatNumber(result.profit_factor, 2);

  const conditionsDiffer = comparisons.length === 2 && (
    !comparisons[0].comparison_identity || !comparisons[1].comparison_identity ||
    JSON.stringify(comparisons[0].comparison_identity) !== JSON.stringify(comparisons[1].comparison_identity)
  );


  return (
    <div className="space-y-3">
      {result.experiment_id && <div className="flex flex-wrap items-center gap-3 text-xs">
        {result.dataset_id && <button type="button" className="underline" disabled={active}
          onClick={() => void reproduce(result.experiment_id!)}>Reproduce from saved data</button>}
        <a className="underline" download href={buildApiUrl(`/api/backtests/experiments/${result.experiment_id}/export`)}>Export experiment</a>
        <details>
          <summary className="cursor-pointer">Archive actions</summary>
          {!confirmRemoval ? <Button type="button" disabled={active}
            onClick={() => setConfirmRemoval(true)}>Remove from active archive</Button> :
          <Button type="button" disabled={active || removing} onClick={() => {
            setRemoving(true);
            setArchiveError('');
            void remove(result.experiment_id!).catch((error: unknown) => {
              setRemoving(false);
              setArchiveError(error instanceof Error ? error.message : 'Could not remove experiment.');
            });
          }}>Confirm archive removal</Button>}
        </details>
        <span role="status">{reproduction || archiveError}</span>
      </div>}
      <nav aria-label="Backtest result sections" className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
        {[
          ['overview', 'Overview'], ['risk', 'Risk'], ['statistics', 'Statistics'], ['trades', 'Trades'],
          ...(comparisons.length > 1 ? [['comparison', 'Comparison']] : []),
          ...(result.signal_diagnostics ? [['diagnostics', 'Diagnostics']] : []),
          ['research', 'Research'],
        ].map(([key, label]) => <a key={key} className="underline" href={`#backtest-${key}`} onClick={() => {
          const element = document.getElementById(`backtest-${key}`);
          if (element instanceof HTMLDetailsElement) element.open = true;
        }}>{label}</a>)}
      </nav>
      {result.validation?.issues.length ? <details className="text-xs">
        <summary>Coverage issues · {result.validation.issues.join(', ')}</summary>
        {result.validation.missing_ranges.map(([start, end]) =>
          <div key={start}>{start} – {end}</div>)}
      </details> : null}
      {result.data_quality_warning ? <Notice tone="warning">{result.data_quality_warning}</Notice> : null}
      <section id="backtest-overview"><Card title={previous ? 'Previous backtest result' : 'Backtest result'}
        subtitle={`${result.symbol} · ${result.interval?.toUpperCase() ?? 'Interval unavailable'} · Variant ${result.variant ?? 'A'} · ${result.effective_start?.slice(0, 10) ?? '—'} to ${result.effective_end?.slice(0, 10) ?? '—'} UTC · ${result.cost_bps_per_side ? "Modeled costs" : "Zero costs"}`}>
        <div className="workstation-metrics">
          <div className="workstation-metric-group workstation-metric-group--highlighted">
            <Stat
              surface={false}
              label="Net Return"
              value={formatPercent(result.net_return_pct, 2, true)}
              tone={result.net_return_pct > 0 ? 'positive' : result.net_return_pct < 0 ? 'negative' : 'neutral'}
              hint={`Final equity ${formatNumber(result.final_equity, 2)} ${result.currency ?? ''}`}
            />
            <Stat surface={false} label={`Net P/L${result.currency ? ` (${result.currency})` : ''}`}
              value={formatNumber(result.net_profit_loss, 2)} tone={result.net_profit_loss >= 0 ? 'positive' : 'negative'} hint="After modeled execution costs" />
          </div>
          <div className="workstation-metric-group workstation-metric-group--three">
            <Stat surface={false} label="Max Drawdown" value={formatPercent(result.max_drawdown_pct)} tone="negative" />
            <Stat surface={false} label="Trades" value={String(result.trade_count)} hint={`Win Rate ${formatPercent(result.win_rate_pct)}`} />
            <Stat surface={false} label="Net Profit Factor" value={profitFactor} />
          </div>
        </div>
      </Card></section>

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
        <Card
          className="xl:col-span-7"
          title="Equity Curve"
          subtitle={`${result.strategy} · ${
            result.direction_mode === 'short_only'
              ? 'Short Only'
              : result.direction_mode === 'long_short'
                ? 'Long + Short'
                : 'Long Only'
          } · ${result.strategy_version}`}
        >
          <div className="mb-2 flex flex-wrap gap-1" aria-label="Equity scale">
            {([['currency', 'Equity'], ['return', 'Return %'], ['log', 'Log equity']] as const).map(([value, label]) =>
              <Button key={value} aria-pressed={scale === value} disabled={value === 'log' && !canLog}
                onClick={() => setScale(value)}>{label}</Button>)}
          </div>
          <TimeSeriesChart
            key={result.experiment_id}
            points={equityPoints}
            benchmark={benchmarkPoints?.length ? benchmarkPoints : undefined}
            cursor={chartCursor}
            range={range}
            onRangeChange={setRange}
            logarithmic={scale === 'log'}
            intraday={intraday}
            height={240}
            color={tokens.colors.marketBlue}
            baseline={baseline}
            valueFormatter={scale === 'return' ? (value) => formatPercent(value, 2) : (value) => formatNumber(value, 2)}
            ariaLabel="Backtest Equity Curve"
          />
        </Card>
        <div id="backtest-risk" className="min-w-0 xl:col-span-5"><Card title="Drawdown" subtitle="From the equity curve">
          <TimeSeriesChart
            key={result.experiment_id}
            points={drawdownPoints}
            cursor={chartCursor}
            range={range}
            onRangeChange={setRange}
            intraday={intraday}
            height={240}
            color={tokens.colors.red}
            baseline={0}
            valueFormatter={(value) => `${formatNumber(value, 2)}%`}
            ariaLabel="Backtest Drawdown Curve"
          />
        </Card></div>
      </div>

      <details id="backtest-statistics" className="backtest-disclosure group panel-surface">
      <summary className="flex cursor-pointer items-center justify-between px-3 py-2.5 text-xs font-semibold hover:bg-terminal-hover">
        Performance and execution metrics
        <Icon name="chevronDown" size={13} className="text-terminal-muted transition-transform group-open:rotate-180" />
      </summary>
      <div className="grid gap-2 border-t border-terminal-border p-2.5 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Gross P/L" value={formatNumber(result.gross_pnl, 2)} />
        <Stat label="Maker Fees" value={formatNumber(result.total_maker_fees, 2)} hint="No passive orders in this strategy" />
        <Stat label="Taker Fees" value={formatNumber(result.total_taker_fees, 2)} />
        <Stat label="Total Fees" value={formatNumber(result.total_fees, 2)} />
        <Stat label="Average Winner" value={formatNumber(result.average_winning_trade, 2)} hint="Net of costs" />
        <Stat label="Average Loser" value={formatNumber(result.average_losing_trade, 2)} hint="Net of costs" />
        <Stat
          label="Expectancy per Trade"
          value={formatNumber(result.expectancy_per_trade, 2)}
          hint="Net of Costs"
        />
        <Stat label="Buy and hold" value={formatPercent(result.buy_hold_return_pct)} hint="Same tradable period and costs" />
        <Stat label="Excess return" value={formatPercent(result.excess_return_pct)} hint="Percentage points over buy and hold" />
        <Stat label="CAGR" value={formatPercent(result.cagr_pct)} hint="At least one year of measured equity" />
        <Stat label="Calmar ratio" value={formatNumber(result.calmar_ratio, 2)} hint="Annual growth / maximum drawdown" />
        <Stat label="Turnover" value={formatNumber(result.two_way_turnover_over_starting_capital, 2)} hint="Traded notional / initial capital" />
        <Stat label="Execution costs" value={formatPercent(result.trading_cost_pct_initial_capital)} hint="Fees and slippage / initial capital" />
        <Stat label="Candles loaded" value={formatNumber(result.history_bars, 0)} hint={result.interval} />
        <Stat label="Tradable history" value={result.effective_bars == null ? '—' : `${result.effective_bars} bars`} hint={result.effective_start?.slice(0, 10)} />
        <Stat label="Sharpe (Annualised)" value={formatNumber(result.sharpe_daily_annualized, 2)} hint={`${result.risk_return_observations ?? '—'} ${result.risk_return_frequency ?? 'daily'} returns`} />
        <Stat label="Sortino (Annualised)" value={formatNumber(result.sortino_daily_annualized, 2)} hint={`${result.risk_return_observations ?? '—'} ${result.risk_return_frequency ?? 'daily'} returns`} />
        <Stat
          label="Costs per Side"
          value={`${formatNumber(result.cost_bps_per_side, 2)} bps`}
          hint={result.data_adjusted === true ? 'Adjusted Data' : result.data_adjusted === false ? 'Unadjusted Data' : 'Adjustment status unknown'}
        />
      </div>
      </details>

      <details id="backtest-trades" className="backtest-disclosure group panel-surface" onToggle={event => setTradesOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer px-3 py-2.5 text-xs font-semibold">Trades · {result.trade_count} round trips</summary>
      {tradesOpen && <div className="border-t border-terminal-border p-3">
        <p className="mb-2 text-xs text-terminal-muted">
          {result.venue_rules ? 'Venue assumptions from ' + result.venue_rules.source : 'Normalized research with theoretical quantities'}
        </p>
        {!!result.rejected_entries?.length && <details className="mb-2 text-xs text-terminal-muted">
          <summary>Rejected entries ({result.rejected_entries.length})</summary>
          <ul className="max-h-40 overflow-auto">
            {result.rejected_entries.map(item => <li key={item.timestamp}>{item.timestamp} · {item.reason}</li>)}
          </ul>
        </details>}
        <ExperimentTrades key={result.experiment_id ?? result.executed_at} result={result} onInspectTrade={inspectTrade} />
      </div>}
      </details>
      <details className="backtest-disclosure group panel-surface">
        <summary className="cursor-pointer px-3 py-2.5 text-xs font-semibold">Trade distributions and period returns</summary>
        <ExperimentStatistics result={result} />
      </details>

      <Card
        title="Strategy Configuration Used"
        subtitle={`${result.strategy_version}${result.executed_at ? ` · ${result.executed_at}` : ''}`}
      >
        <div className="grid gap-1 text-2xs sm:grid-cols-3 lg:grid-cols-5">
          {STRATEGY_FIELDS.map((field) => (
            <div
              key={field.key}
              className="flex items-baseline justify-between gap-2 rounded border border-terminal-borderSoft bg-terminal-panel px-2 py-1"
            >
              <span className="truncate text-terminal-muted">{field.label}</span>
              <strong className="shrink-0 font-semibold text-terminal-text">
                {result.strategy_config[field.key]}
              </strong>
            </div>
          ))}
        </div>
        <div className="mt-1.5 grid gap-1 text-2xs sm:grid-cols-2 lg:grid-cols-4">
          {Object.entries({
            'Fast SMA': 'sma_fast',
            'Slow SMA': 'sma_slow',
            RSI: 'rsi',
            ADX: 'adx',
            ATR: 'atr',
            'Donchian Entry Level': 'donchian_entry',
            'Donchian Exit Level': 'donchian_exit',
            'Relative Volume': 'relative_volume',
          }).map(([label, key]) => (
            <div
              key={key}
              className="workstation-subcard flex items-baseline justify-between gap-2 px-2 py-1"
            >
              <span className="truncate text-terminal-muted">Latest {label}</span>
              <strong className="num shrink-0 font-semibold text-terminal-text">
                {formatNumber(result.strategy_indicators[key] ?? null, 2)}
              </strong>
            </div>
          ))}
        </div>
      </Card>

      {comparisons.length > 1 ? (<section id="backtest-comparison">
        <Card
          title="Backtest Comparison"
          subtitle="Only equivalent symbol, date and execution conditions should be compared."
        >
          <div className="workstation-ledger-scroll" role="region" aria-label="Backtest comparison table" tabIndex={0}>
            <table className="workstation-table workstation-comparison-table text-left text-2xs">
              <thead>
                <tr>
                  <th scope="col">Metric / Parameter</th>
                  {comparisons.map((item, index) => (
                    <th
                      key={`${item.executed_at}-${index}`}
                      scope="col"
                      className="text-right"
                    >
                      Run {index + 1} · {item.symbol}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {COMPARISON_METRICS.map((metric) => (
                  <tr key={metric.label}>
                    <th scope="row" className="font-normal text-terminal-muted">{metric.label}</th>
                    {comparisons.map((item, index) => (
                      <td key={index} className="num text-right text-terminal-text">
                        {metric.value(item)}
                      </td>
                    ))}
                  </tr>
                ))}
                {STRATEGY_FIELDS.map((field) => (
                  <tr key={field.key}>
                    <th scope="row" className="font-normal text-terminal-muted">{field.label}</th>
                    {comparisons.map((item, index) => (
                      <td key={index} className="num text-right text-terminal-text">
                        {item.strategy_config[field.key]}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {conditionsDiffer ? (
            <p className="mt-2 text-2xs text-terminal-amber">
              Research conditions differ or are unavailable for an archived run.
            </p>
          ) : null}
        </Card></section>
      ) : null}

      {result.signal_diagnostics && <details id="backtest-diagnostics" className="backtest-disclosure group panel-surface">
        <summary className="cursor-pointer px-3 py-2.5 text-xs font-semibold">Signal diagnostics</summary>
        <dl className="grid gap-2 border-t border-terminal-border p-3 sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(result.signal_diagnostics).map(([key, value]) => <div key={key} className="flex justify-between gap-2 text-xs">
            <dt className="capitalize text-terminal-muted">{key.replaceAll('_', ' ')}</dt><dd className="num">{value.toLocaleString()}</dd>
          </div>)}
        </dl>
      </details>}
      {result.limitations.length > 0 ? (
        <Card title="Model Limitations">
          <ul className="list-disc space-y-0.5 pl-4 text-2xs leading-relaxed text-terminal-muted">
            {result.limitations.map((limitation) => (
              <li key={limitation}>{limitation}</li>
            ))}
          </ul>
        </Card>
      ) : null}
    </div>
  );
});
