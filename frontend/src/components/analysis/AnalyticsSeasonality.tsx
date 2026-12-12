import { useMemo, useState } from 'react';
import type { CandlesResponse, Market } from '../../types/api';
import { formatPercent, toneForNumber } from '../../utils/format';
import { Select } from '../common/Select';
import { basisLabel } from './AnalyticsOverview';
import { MONTHS, monthlyReturns, type DailyObservation } from './analysisHistory';

export function AnalyticsSeasonality({ observations, market, history }: {
  observations: DailyObservation[]; market: Market; history?: CandlesResponse;
}) {
  const [firstYear, setFirstYear] = useState('all');
  const [secondYear, setSecondYear] = useState('all');
  const samples = useMemo(() => monthlyReturns(observations, market), [observations, market]);
  const years = useMemo(() => [...new Set(samples.map(row => row.year))].sort((a, b) => b - a), [samples]);
  const months = useMemo(() => MONTHS.map((label, month) => ({
    label,
    rows: samples.filter(row => row.month === month),
  })), [samples]);
  const yearOptions = ['all', ...years.map(String)].map(year => ({ value: year, label: year === 'all' ? 'All years' : year }));
  const hasEnoughHistory = samples.length > 0;
  const selectedYears = [firstYear, secondYear].filter((year, index, values) =>
    year !== 'all' && values.indexOf(year) === index && years.includes(Number(year)));
  const tableYears = selectedYears.length ? selectedYears.map(Number) : years;
  const formatReturn = (value: number | null) => formatPercent(value, 2, true);
  return (
    <section className="analytics-section" aria-labelledby="analytics-seasonality">
      <header className="analytics-section-heading"><h2 id="analytics-seasonality">Seasonality</h2>
        {history && <span>{basisLabel(history)} · {history.source}</span>}</header>
      {!hasEnoughHistory ? <p className="analytics-section-note">At least one complete month with a verified preceding close is required.</p> : <>
        <h3 className="analytics-subheading">Monthly return distribution</h3>
        <div className="analytics-table-scroll" tabIndex={0} aria-label="Monthly return distribution">
          <table className="analytics-data-table num">
            <thead><tr><th scope="col">Month</th><th scope="col">Average</th><th scope="col">Lowest</th>
              <th scope="col">Highest</th><th scope="col">Positive</th><th scope="col">Samples</th></tr></thead>
            <tbody>{months.map(({ label, rows }) => {
              const values = rows.map(row => row.value);
              const average = values.length ? values.reduce((total, value) => total + value, 0) / values.length : null;
              return <tr key={label}>
                <th scope="row">{label}</th>
                <td data-tone={toneForNumber(average)}>{formatReturn(average)}</td>
                <td>{formatReturn(values.length ? Math.min(...values) : null)}</td>
                <td>{formatReturn(values.length ? Math.max(...values) : null)}</td>
                <td>{formatPercent(values.length ? 100 * values.filter(value => value > 0).length / values.length : null, 0)}</td>
                <td>{values.length}</td>
              </tr>;
            })}</tbody>
          </table>
        </div>
        <div className="analytics-section-heading analytics-seasonal-controls">
          <h3 className="analytics-subheading">Year-by-year returns</h3>
          <div className="flex flex-wrap gap-2">
            <Select aria-label="Seasonality first year" value={firstYear} options={yearOptions} onChange={event => setFirstYear(event.target.value)} />
            <Select aria-label="Seasonality second year" value={secondYear} options={yearOptions} onChange={event => setSecondYear(event.target.value)} />
          </div>
        </div>
        <div className="analytics-table-scroll" tabIndex={0} aria-label="Year-by-year returns">
          <table className="analytics-data-table analytics-seasonal-table num">
            <thead><tr><th scope="col">Year</th>{MONTHS.map(label => <th key={label} scope="col">{label}</th>)}<th scope="col">Full year</th></tr></thead>
            <tbody>{tableYears.map(year => {
              const values = months.map(({ rows }) => rows.find(row => row.year === year)?.value ?? null);
              const total = values.every(value => value !== null)
                ? (values.reduce((product, value) => product * (1 + value / 100), 1) - 1) * 100 : null;
              return <tr key={year}><th scope="row">{year}</th>{values.map((value, month) =>
                <td key={MONTHS[month]} data-tone={toneForNumber(value)}>{formatReturn(value)}</td>)}
                <td data-tone={toneForNumber(total)}>{formatReturn(total)}</td></tr>;
            })}</tbody>
          </table>
        </div>
      </>}
      <p className="analytics-section-note">Monthly returns use completed daily closes. Current and unsupported months are excluded. Past performance does not predict future results.</p>
    </section>
  );
}
