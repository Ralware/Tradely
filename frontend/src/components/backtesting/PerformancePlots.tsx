import { useState } from 'react';
import type { BacktestResult } from '../../types/api';
import { formatNumber } from '../../utils/format';
import { Select } from '../common/Field';
import { available, display, percent, pnl, tone, type Value } from './performance';

type Observation = { label: string; value: Value };

function extent(rows: Observation[]) {
  return rows.reduce((max, { value }) => available(value) ? Math.max(max, Math.abs(value)) : max, 0);
}

export function Columns({ rows, label, format }: {
  rows: Observation[]; label: string; format: (value: Value) => string;
}) {
  const max = extent(rows);
  const [hover, setHover] = useState<number>();
  const [focused, setFocused] = useState<number>();
  const current = hover ?? focused;
  const active = (current === undefined ? undefined : rows[current]) ?? [...rows].reverse().find(row => available(row.value));
  if (!active) return <p>No observations available.</p>;
  return <div className="bt-columns">
    <div className="bt-heading">
      <small>{label}</small>
      <span>{active.label}　<strong data-tone={tone(active.value)}>{format(active.value)}</strong></span>
    </div>
    <div className="bt-chart">
      <div className="bt-axis">
        <span>{max ? format(max) : ''}</span><span>{format(0)}</span><span>{max ? format(-max) : ''}</span>
      </div>
      <div className="bt-scroll" role="region" aria-label={label} tabIndex={0}
        onPointerLeave={() => setHover(undefined)} onBlur={() => setFocused(undefined)}>
        <div className="bt-bars" style={{ minWidth: rows.length * 12 }}>
          {rows.map(({ label: period, value }, index) =>
            <span key={period} tabIndex={index === (focused ?? 0) ? 0 : -1}
              onKeyDown={event => {
                const el = event.currentTarget;
                const next = event.key === 'ArrowLeft' ? el.previousElementSibling :
                  event.key === 'ArrowRight' ? el.nextElementSibling : null;
                if (next instanceof HTMLElement) {
                  event.preventDefault();
                  next.focus();
                }
              }} onPointerEnter={() => setHover(index)} onFocus={() => { setHover(undefined); setFocused(index); }}
              role="img" title={period + ' · ' + format(value)} aria-label={period + ' · ' + format(value)} data-tone={tone(value)}>
              {available(value) ? <i style={{
                height: value ? Math.abs(value) / max * 50 + '%' : 1,
                [value > 0 ? 'bottom' : 'top']: '50%',
              }} /> : <small className="bt-missing">—</small>}
              {(index === 0 || index === rows.length - 1 || (index % 8 === 0 && rows.length - index > 6)) &&
                <small className="bt-x">{period}</small>}
            </span>)}
        </div>
      </div>
    </div>
  </div>;
}

const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function PeriodReturns({ result }: { result: BacktestResult }) {
  const [period, setPeriod] = useState('monthly');
  const monthly = new Map(result.monthly_returns?.map(row => [row.period, row.return_pct]));
  const annual = new Map(result.annual_returns?.map(row => [row.period, row.return_pct]));
  const observed = [...monthly.keys(), ...annual.keys()].map(key => Number(key.slice(0, 4))).filter(Number.isInteger);
  const years = observed.length ? Array.from({ length: Math.max(...observed) - Math.min(...observed) + 1 },
    (_, i) => String(Math.min(...observed) + i)) : [];
  const yearRows = years.map(year => ({
    year, values: months.map((_, i) => monthly.get(year + '-' + String(i + 1).padStart(2, '0'))),
  }));
  const monthRows = yearRows.flatMap(({ year, values }) => values.map((value, index) =>
    ({ label: year + '-' + String(index + 1).padStart(2, '0'), value })));
  const max = extent(monthRows);
  const rows = period === 'monthly' ? monthRows : years.map(label => ({ label, value: annual.get(label) }));
  return <section className="bt-section">
    <div className="bt-heading">
      <h3>Period returns</h3>
      <Select label="Returns by period" value={period} onChange={event => setPeriod(event.target.value)}
        options={[{ value: 'monthly', label: 'Monthly' }, { value: 'annual', label: 'Annual' }]} />
    </div>
    {years.length ? <>
      <Columns rows={rows} label={(period === 'monthly' ? 'Monthly' : 'Annual') + ' return (%)'} format={percent} />
      <div className="bt-heat" role="region" aria-label="Returns for observed periods" tabIndex={0}>
        <table>
          <thead><tr><th>Year</th>{months.map(month => <th key={month}>{month}</th>)}<th>Annual</th></tr></thead>
          <tbody>{yearRows.map(({ year, values }) =>
            <tr key={year}>
              <th scope="row">{year}</th>
              {values.map((value, index) => <td key={index} data-tone={tone(value)}
                style={available(value) && value ? { backgroundColor: 'color-mix(in srgb, currentColor ' +
                  (9 + 19 * Math.abs(value) / max) + '%, transparent)' } : undefined}>
                {percent(value)}
              </td>)}
              <td data-tone={tone(annual.get(year))}>{percent(annual.get(year))}</td>
            </tr>)}</tbody>
        </table>
      </div>
      <small>— Unavailable · Annual returns cover the evaluated portion of each year.</small>
    </> : <p>Period returns unavailable.</p>}
  </section>;
}

function Bars({ title, rows, format = pnl }: {
  title: string; rows: Observation[]; format?: (value: Value) => string;
}) {
  const max = extent(rows);
  return <div>
    {title && <h4>{title}</h4>}
    {rows.some(row => available(row.value)) ? rows.map(({ label, value }) =>
      <div key={label} className="bt-row" data-tone={tone(value)}>
        <span>{label}</span><div>{!!value && available(value) && <i style={{
          width: Math.abs(value) / max * 50 + '%', [value > 0 ? 'left' : 'right']: '50%',
        }} />}</div>
        <span>{format(value)}</span>
      </div>) : <p>Unavailable for this sample.</p>}
  </div>;
}

export function TradePerformance({ result }: { result: BacktestResult }) {
  const distribution = result.trade_distribution;
  const unit = result.currency ?? 'native currency';
  const share = distribution?.top_share_positive_pnl;
  const counts = [
    ['Wins', result.win_count, 'positive'], ['Losses', result.loss_count, 'negative'],
    ['Even', result.break_even_count, undefined],
  ] as const;
  const percentiles = (metric: 'net_return_pct' | 'r_multiple') => distribution?.percentiles?.map((p, index) =>
    ({ label: 'P' + p, value: distribution[metric]?.[index] })) ?? [];
  return <section className="bt-section">
    <div className="bt-heading"><h3>Trade performance</h3><small>{formatNumber(result.trade_count)} completed trades</small></div>
    {!result.trade_count ? <p>No completed trades in this evaluation.</p> : <>
      <div className="bt-groups">
        <div>
          <h4>Outcomes · trades</h4>
          <div className="bt-counts">{counts.map(([name, count, color]) =>
            <span key={name}>{name} <strong data-tone={count ? color : undefined}>{formatNumber(count, 0)}</strong></span>)}</div>
          {counts.every(([, count]) => available(count)) && <div className="bt-strip">
            {counts.map(([name, count, color]) => <i key={name} data-tone={color} style={{ flex: count }} />)}
          </div>}
          <h4>Largest winner’s share of gains</h4>
          {available(share) ? <div className="bt-share">
            <div className="bt-strip"><i data-tone="positive" style={{ width: share * 100 + '%' }} /></div>
            {display(share * 100, '%')}
          </div> : <p>No share available.</p>}
        </div>
        <div>
          <Bars title={'Net P&L · ' + unit} rows={['LONG', 'SHORT'].map(side => ({
            label: side === 'LONG' ? 'Long' : 'Short', value: result.by_direction?.[side]?.net_pnl,
          }))} />
          <small>Net P&amp;L excluding winners</small>
          <Bars title="" rows={[
            { label: 'Top 1', value: distribution?.net_without_largest },
            { label: 'Top ' + distribution?.excluded_winners, value: distribution?.net_without_top },
          ].filter((_, i) => !i || (distribution?.excluded_winners ?? 0) > 1)} />
        </div>
        {result.trade_count >= 2 ? <>
          <Bars title="Net trade return · percentiles (%)" rows={percentiles('net_return_pct')} format={percent} />
          <Bars title="Realized R · percentiles" rows={percentiles('r_multiple')} format={v => display(v, 'R', true)} />
        </> : <p>One observation cannot show a distribution.</p>}
      </div>
      <small>Cumulative realized P&amp;L and mean trade return (%) are unavailable for this run.</small>
    </>}
  </section>;
}
