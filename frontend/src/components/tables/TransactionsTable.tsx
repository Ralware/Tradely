import type { Transaction } from '../../types/api';
import { cn, formatDateTime, formatMoney, formatNumber, formatSignedFixed, toneForNumber } from '../../utils/format';
import { directionLabel, positionActivity, positionLabels } from '../../utils/positionTerminology';
import { Badge } from '../common/Badge';
import { Button } from '../common/Button';
import { EmptyState } from '../common/States';

function toneClass(value: number | null | undefined): string {
  const tone = toneForNumber(value);
  return tone === 'positive' ? 'text-terminal-green' : tone === 'negative' ? 'text-terminal-red' : 'text-terminal-muted';
}
function amountOf(transaction: Transaction): number | null {
  if (transaction.actual_amount != null) return transaction.actual_amount;
  if (transaction.amount !== undefined && transaction.amount !== null) return transaction.amount;
  return transaction.quantity && transaction.price ? transaction.quantity * transaction.price : null;
}
export function TransactionsTable({ transactions, onDelete, deleting }: {
  transactions: Transaction[];
  onDelete?: (transaction: Transaction) => void;
  deleting?: number | null;
}) {
  if (transactions.length === 0) {
    return <EmptyState title="No Transactions Recorded" description="Recorded Long and Short position entries and closes will appear here." icon="portfolio" />;
  }
  return (
    <div className="workstation-ledger-scroll" role="region" aria-label="Recorded transactions" tabIndex={0}>
      <table className="workstation-table workstation-ledger-table text-left text-xs">
        <thead>
          <tr>
            <th scope="col">Time</th>
            <th scope="col">Symbol</th>
            <th scope="col">Action / Direction</th>
            <th scope="col" className="text-right">Notional</th>
            <th scope="col" className="text-right">{positionLabels.size}</th>
            <th scope="col" className="text-right">Price</th>
            <th scope="col" className="text-right">Fees</th>
            <th scope="col" className="text-right">Realized P&amp;L</th>
            <th scope="col">Notes</th>
            {onDelete ? <th scope="col" className="text-right">Action</th> : null}
          </tr>
        </thead>
        <tbody>{transactions.map((transaction) => {
          const amount = amountOf(transaction);
          const { direction, action, close: closesExposure } = positionActivity(transaction);
          const label = `${action} ${directionLabel(direction)}`;
          return <tr key={transaction.id}>
            <td className="num text-terminal-muted">{formatDateTime(transaction.trade_time)}</td>
            <td><span className="font-medium text-terminal-text">{transaction.symbol}</span>{transaction.instrument_name || transaction.name ? <p className="truncate text-2xs text-terminal-muted">{transaction.instrument_name ?? transaction.name}</p> : null}</td>
            <td><Badge tone={direction === 'LONG' ? 'positive' : 'negative'}>{label}</Badge></td>
            <td className="num text-right text-terminal-text">{formatMoney(amount, transaction.currency)}</td>
            <td className="num text-right text-terminal-text">{formatNumber(transaction.quantity, 8)}</td>
            <td className="num text-right text-terminal-text">{formatMoney(transaction.price, transaction.currency, 6)}</td>
            <td className="num text-right text-terminal-muted">{formatMoney(transaction.fees, transaction.currency)}</td>
            <td className={cn('num text-right', closesExposure ? toneClass(transaction.realised_pnl) : 'text-terminal-muted')}>{closesExposure ? `${formatSignedFixed(transaction.realised_pnl ?? null, 2)} ${transaction.currency}` : '—'}</td>
            <td className="max-w-[200px] truncate text-terminal-muted">{transaction.notes ?? '—'}</td>
            {onDelete ? <td className="text-right"><Button size="sm" variant="danger" icon="trash" loading={deleting === transaction.id} onClick={() => onDelete(transaction)} aria-label={`Delete ${label} ${transaction.symbol}`}>Delete</Button></td> : null}
          </tr>;
        })}</tbody>
      </table>
    </div>
  );
}
