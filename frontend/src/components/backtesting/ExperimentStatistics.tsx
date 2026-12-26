import { useState } from 'react';
import type { BacktestResult } from '../../types/api';
import { formatNumber, formatPercent } from '../../utils/format';
import { Select } from '../common/Field';
import { Stat } from '../common/Stat';

export function ExperimentStatistics({ result }: { result: BacktestResult }) {
  const [period, setPeriod] = useState('monthly');
  const history = (period === 'monthly' ? result.monthly_returns : result.annual_returns) ?? [];
  const max = history.reduce((largest, row) => Math.max(largest, Math.abs(row.return_pct)), 0);
  const distribution = result.trade_distribution;
  return <div className="backtest-statistics space-y-3">
    <div className="backtest-statistics-grid">
      <Stat surface={false} label="Drawdown duration" value={formatNumber(result.max_drawdown_days, 1)} hint="Days below the prior equity peak" />
      <Stat surface={false} label="Consecutive losses" value={formatNumber(result.max_consecutive_losses, 0)} />
      <Stat surface={false} label="Mean exact holding hours" value={formatNumber(result.average_duration_hours, 1)} />
      <Stat surface={false} label="Exposure range" value={result.exposure_pct_min == null ? '—' :
        `${formatPercent(result.exposure_pct_min)} to ${formatPercent(result.exposure_pct_max)}`} />
      {Object.entries(result.by_direction ?? {}).map(([side, data]) => <Stat surface={false} key={side} label={`${side} net P&L`}
        value={formatNumber(data.net_pnl, 2)} hint={`${data.trade_count} round trips · ${result.currency ?? 'Native currency'}`} />)}
    </div>
    {distribution?.percentiles?.length ? <>
      <div className="backtest-statistics-grid">
        <Stat surface={false} label="Largest gain" value={formatNumber(distribution.largest_gain, 2)} />
        <Stat surface={false} label="Largest loss" value={formatNumber(distribution.largest_loss, 2)} />
        <Stat surface={false} label="Largest winner’s share of gains" value={formatPercent(
          distribution.top_share_positive_pnl == null ? null : distribution.top_share_positive_pnl * 100)} />
        <Stat surface={false} label="Net P&L excluding the top winner" value={formatNumber(distribution.net_without_largest, 2)} />
        <Stat surface={false} label={`Net P&L excluding top ${distribution.excluded_winners ?? 0} winners`}
          value={formatNumber(distribution.net_without_top, 2)} />
      </div>
      <div className="workstation-ledger-scroll" role="region" aria-label="Trade distribution" tabIndex={0}>
        <table className="workstation-table backtest-distribution-table text-left text-xs">
          <thead><tr><th>Trade distribution</th>{distribution.percentiles.map(value => <th key={value} className="text-right">{value}th percentile</th>)}</tr></thead>
          <tbody>
            <tr><th>Net trade return</th>{distribution.net_return_pct?.map((value, i) => <td key={i} className="num text-right">{formatPercent(value)}</td>)}</tr>
            <tr><th>Realized R-multiple</th>{distribution.r_multiple?.map((value, i) => <td key={i} className="num text-right">{formatNumber(value, 2)}</td>)}</tr>
          </tbody>
        </table>
      </div>
    </> : null}
    {history.length > 0 && <div className="space-y-2">
      <Select label="Returns by period" value={period} onChange={event => setPeriod(event.target.value)}
        options={[{ value: 'monthly', label: 'Monthly' }, { value: 'annual', label: 'Annual' }]} />
      <div className="max-h-72 space-y-1 overflow-y-auto" aria-label="Returns for observed periods">
        {history.map(row => <div key={row.period} className="grid grid-cols-[4rem_1fr_4.5rem] items-center gap-2 text-xs">
          <span className="num">{row.period}</span>
          <div className="relative h-2 bg-terminal-panel" aria-hidden="true">
            <span className={`absolute h-full ${row.return_pct >= 0 ? 'bg-terminal-green' : 'bg-terminal-red'}`}
              style={{
                width: `${max ? Math.abs(row.return_pct) / max * 50 : 0}%`,
                ...(row.return_pct >= 0 ? { left: '50%' } : { right: '50%' }),
              }} />
          </div>
          <span className="num text-right">{formatPercent(row.return_pct)}</span>
        </div>)}
      </div>
    </div>}
  </div>;
}
