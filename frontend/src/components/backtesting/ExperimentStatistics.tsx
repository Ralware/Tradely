import type { BacktestResult } from '../../types/api';
import { formatNumber } from '../../utils/format';
import { available, display, percent, pnl, tone, type Value } from './performance';

type Metric = [string, string, Value?];

export function Metrics({ rows, className }: { rows: Metric[]; className?: string }) {
  return <dl className={className}>
    {rows.map(([label, value, amount]) =>
      <div key={label}><dt>{label}</dt><dd data-tone={tone(amount)}>{value}</dd></div>)}
  </dl>;
}

export const profitFactor = (result: BacktestResult) =>
  result.profit_factor === 'infinite' ? '∞' : display(result.profit_factor);

export function Overview({ result: r }: { result: BacktestResult }) {
  return <Metrics className="bt-overview" rows={[
    ['Initial capital', display(r.initial_capital)],
    ['Final equity', display(r.final_equity), r.net_profit_loss],
    ['Net P&L', pnl(r.net_profit_loss), r.net_profit_loss],
    ['Net return', percent(r.net_return_pct), r.net_return_pct],
    ['Max drawdown', display(r.max_drawdown_pct, '%'), r.max_drawdown_pct],
    ['Execution costs', display(r.total_execution_costs)],
    ['Sharpe · annualized', display(r.sharpe_daily_annualized), r.sharpe_daily_annualized],
    ['Sortino · annualized', display(r.sortino_daily_annualized), r.sortino_daily_annualized],
    ['Net profit factor', profitFactor(r)],
    ['Win rate', display(r.win_rate_pct, '%')],
    ['Total trades', formatNumber(r.trade_count, 0)],
    ['Expectancy / trade', pnl(r.expectancy_per_trade), r.expectancy_per_trade],
  ]} />;
}

export function ExperimentStatistics({ result: r }: { result: BacktestResult }) {
  const d = r.trade_distribution;
  const share = d?.top_share_positive_pnl;
  const directions = r.by_direction ?? {};
  const sides = [...new Set(['LONG', 'SHORT', ...Object.keys(directions)])];
  return <>
    <div className="bt-groups bt-stats">
      <div><h4>Risk &amp; exposure</h4>
        <Metrics rows={[
          ['Maximum drawdown', display(r.max_drawdown_pct, '%'), r.max_drawdown_pct],
          ['Drawdown duration', display(r.max_drawdown_days, ' days')],
          ['Bars underwater · max', formatNumber(r.max_drawdown_bars)],
          ['Consecutive losses · max', formatNumber(r.max_consecutive_losses)],
          ['Market exposure', available(r.exposure_pct_min) && available(r.exposure_pct_max)
            ? display(r.exposure_pct_min, '%') + ' – ' + display(r.exposure_pct_max, '%') : '—'],
          ['Mean exact holding time', display(r.average_duration_hours, ' h')],
        ]} />
      </div>
      <div><h4>Trade statistics</h4>
        <Metrics rows={[
          ['Largest gain', pnl(d?.largest_gain), d?.largest_gain],
          ['Largest loss', pnl(d?.largest_loss), d?.largest_loss],
          ['Average winner', pnl(r.average_winning_trade), r.average_winning_trade],
          ['Average loser', pnl(r.average_losing_trade), r.average_losing_trade],
          ['Expectancy per trade', pnl(r.expectancy_per_trade), r.expectancy_per_trade],
          ['Net profit factor', profitFactor(r)],
        ]} />
      </div>
      <div><h4>Directional performance</h4>
        <Metrics rows={sides.flatMap((side): Metric[] => [
          [side + ' trades', formatNumber(directions[side]?.trade_count)],
          [side + ' net P&L', pnl(directions[side]?.net_pnl), directions[side]?.net_pnl],
        ])} />
      </div>
      <div><h4>Profit concentration</h4>
        <Metrics rows={[
          ['Largest winner’s share of gains', available(share) ? display(share * 100, '%') : '—'],
          ['Net P&L excluding the top winner', pnl(d?.net_without_largest), d?.net_without_largest],
          ['Net P&L excluding top winners (' + (d?.excluded_winners ?? '—') + ')', pnl(d?.net_without_top), d?.net_without_top],
        ]} />
      </div>
    </div>
    {d?.percentiles?.length ? <div role="region" aria-label="Trade distribution" tabIndex={0}>
      <table>
        <thead><tr><th scope="col">Trade distribution · n = {r.trade_count}</th>
          {d.percentiles.map(value => <th scope="col" key={value}>P{value}</th>)}</tr></thead>
        <tbody>
          <tr><th scope="row">Net trade return</th>{d.percentiles.map((p, i) =>
            <td key={p} data-tone={tone(d.net_return_pct?.[i])}>{percent(d.net_return_pct?.[i])}</td>)}</tr>
          <tr><th scope="row">Realized R-multiple</th>{d.percentiles.map((p, i) =>
            <td key={p} data-tone={tone(d.r_multiple?.[i])}>{display(d.r_multiple?.[i], 'R', true)}</td>)}</tr>
        </tbody>
      </table>
    </div> : <p>Trade percentiles unavailable.</p>}
  </>;
}

export function Assumptions({ result: r }: { result: BacktestResult }) {
  return <>
    <div className="bt-groups bt-stats">
      <div><h4>Execution</h4><Metrics rows={[
        ['Strategy', r.strategy ?? r.strategy_id ?? '—'],
        ['Execution mode', r.execution_mode ?? '—'],
        ['Costs per side', display(r.cost_bps_per_side, ' bps')],
        ['Total fees', display(r.total_fees)],
        ['Slippage', display(r.total_slippage)],
        ['Execution costs', display(r.total_execution_costs)],
      ]} /></div>
      <div><h4>Evaluation</h4><Metrics rows={[
        ['Source', r.source ?? '—'],
        ['Evaluated bars', formatNumber(r.effective_bars)],
        ['Risk observations', formatNumber(r.risk_return_observations)],
        ['Volatility · annualized', display(r.annualized_volatility_pct, '%')],
        ['Buy & hold return', percent(r.buy_hold_return_pct), r.buy_hold_return_pct],
        ['Excess return', percent(r.excess_return_pct), r.excess_return_pct],
      ]} /></div>
    </div>
    {!!r.limitations?.length && <ul>{r.limitations.map((item, i) => <li key={i}>{item}</li>)}</ul>}
  </>;
}
