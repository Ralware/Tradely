import type { TechnicalCounts, TechnicalRow } from '../../types/api';
import { formatFixed } from '../../utils/format';

function indicatorName(row: TechnicalRow): string {
  const values = Object.values(row.parameters);
  return values.length > 0 && !/\([^)]*\)$/.test(row.name) ? `${row.name} (${values.join(', ')})` : row.name;
}

export function TechnicalTable({ title, rows, summary }: {
  title: string;
  rows: TechnicalRow[];
  summary: TechnicalCounts;
}) {
  return <section aria-label={`${title}, ${summary.available} of ${summary.total} indicators available`}>
    <h2>{title}</h2>
    <table>
      <thead><tr><th scope="col">Name</th><th scope="col">Value</th><th scope="col">Action</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.key}>
        <td>{indicatorName(row)}</td>
        <td>{formatFixed(row.value, row.precision)}</td>
        <td data-action={row.action}>{row.action === 'Unavailable' ? '—' : row.action}</td>
      </tr>)}</tbody>
    </table>
  </section>;
}
