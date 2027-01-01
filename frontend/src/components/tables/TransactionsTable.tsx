import { Trash2 } from 'lucide-react';
import type { Transaction } from '../../types/api';
import { formatDateTime, formatMoney, formatNumber, formatSignedFixed } from '../../utils/format';
import { directionLabel, positionActivity, positionLabels } from '../../utils/positionTerminology';
import { Badge } from '../common/Badge';
import { Button } from '../common/Button';
import { EmptyState } from '../common/States';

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
    return <EmptyState title="No Transactions Recorded" description="Recorded Long and Short position entries and closes will appear here." />;
  }
  return (
    <div role="region" aria-label="Recorded transactions" tabIndex={0}>
      <table>
        <thead>
          <tr>
            <th scope="col">Time</th>
            <th scope="col">Symbol</th>
            <th scope="col">Action / Direction</th>
            <th scope="col">Notional</th>
            <th scope="col">{positionLabels.size}</th>
            <th scope="col">Price</th>
            <th scope="col">Fees</th>
            <th scope="col">Realized P&amp;L</th>
            <th scope="col">Notes</th>
            {onDelete ? <th scope="col">Action</th> : null}
          </tr>
        </thead>
        <tbody>{transactions.map((transaction) => {
          const amount = amountOf(transaction);
          const { direction, action, close: closesExposure } = positionActivity(transaction);
          const label = `${action} ${directionLabel(direction)}`;
          return <tr key={transaction.id}>
            <td>{formatDateTime(transaction.trade_time)}</td>
            <td><span>{transaction.symbol}</span>{transaction.instrument_name || transaction.name ? <p>{transaction.instrument_name ?? transaction.name}</p> : null}</td>
            <td><Badge>{label}</Badge></td>
            <td>{formatMoney(amount, transaction.currency)}</td>
            <td>{formatNumber(transaction.quantity, 8)}</td>
            <td>{formatMoney(transaction.price, transaction.currency, 6)}</td>
            <td>{formatMoney(transaction.fees, transaction.currency)}</td>
            <td data-tone={closesExposure && transaction.realised_pnl
              ? transaction.realised_pnl > 0 ? 'positive' : 'negative' : undefined}>{closesExposure ? `${formatSignedFixed(transaction.realised_pnl ?? null, 2)} ${transaction.currency}` : '—'}</td>
            <td>{transaction.notes ?? '—'}</td>
            {onDelete ? <td><Button destructive className="icon-button" loading={deleting === transaction.id} onClick={() => onDelete(transaction)} aria-label={`Delete ${label} ${transaction.symbol}`} title="Delete transaction"><Trash2 aria-hidden="true" /></Button></td> : null}
          </tr>;
        })}</tbody>
      </table>
    </div>
  );
}
