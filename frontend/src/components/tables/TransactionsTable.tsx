import type { Transaction } from '../../types/api';
import { cn, formatDateTime, formatMoney, formatNumber, formatSignedFixed, toneForNumber } from '../../utils/format';
import { Badge } from '../common/Badge';
import { Button } from '../common/Button';
import { EmptyState } from '../common/States';

function toneClass(value: number | null | undefined): string {
  const tone = toneForNumber(value);
  return tone === 'positive' ? 'text-terminal-green' : tone === 'negative' ? 'text-terminal-red' : 'text-terminal-muted';
}
function amountOf(transaction: Transaction): number | null {
  if (transaction.amount !== undefined && transaction.amount !== null) return transaction.amount;
  return transaction.quantity && transaction.price ? transaction.quantity * transaction.price : null;
}
function intentOf(transaction: Transaction): NonNullable<Transaction['intent']> { return transaction.intent ?? transaction.side; }
function intentLabel(intent: NonNullable<Transaction['intent']>): string {
  switch (intent) {
    case 'BUY': return 'Long entry';
    case 'SELL': return 'Long close';
    case 'SELL_SHORT': return 'Short entry';
    case 'BUY_TO_COVER': return 'Short close';
  }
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
    <div className="overflow-x-auto">
      <table className="w-full min-w-[900px] border-collapse text-xs">
        <thead><tr className="border-b border-terminal-border text-left text-2xs text-terminal-muted">
          <th className="py-1.5 pr-3 font-medium">Time</th><th className="py-1.5 pr-3 font-medium">Symbol</th><th className="py-1.5 pr-3 font-medium">Position</th>
          <th className="py-1.5 pr-3 text-right font-medium">Notional</th><th className="py-1.5 pr-3 text-right font-medium">Quantity</th>
          <th className="py-1.5 pr-3 text-right font-medium">Price</th><th className="py-1.5 pr-3 text-right font-medium">Fees</th>
          <th className="py-1.5 pr-3 text-right font-medium">Realized P&amp;L</th><th className="py-1.5 pr-3 font-medium">Notes</th>
          {onDelete ? <th className="py-1.5 text-right font-medium">Action</th> : null}
        </tr></thead>
        <tbody>{transactions.map((transaction) => {
          const amount = amountOf(transaction);
          const intent = intentOf(transaction);
          const closesExposure = intent === 'SELL' || intent === 'BUY_TO_COVER';
          return <tr key={transaction.id} className="border-b border-terminal-borderSoft last:border-0">
            <td className="num py-1.5 pr-3 text-terminal-muted">{formatDateTime(transaction.trade_time)}</td>
            <td className="py-1.5 pr-3"><span className="font-medium text-terminal-text">{transaction.symbol}</span>{transaction.instrument_name || transaction.name ? <p className="truncate text-2xs text-terminal-muted">{transaction.instrument_name ?? transaction.name}</p> : null}</td>
            <td className="py-1.5 pr-3"><Badge tone={intent === 'BUY' || intent === 'BUY_TO_COVER' ? 'positive' : 'negative'}>{intentLabel(intent)}</Badge></td>
            <td className="num py-1.5 pr-3 text-right text-terminal-text">{formatMoney(amount, transaction.currency)}</td>
            <td className="num py-1.5 pr-3 text-right text-terminal-text">{formatNumber(transaction.quantity, 8)}</td>
            <td className="num py-1.5 pr-3 text-right text-terminal-text">{formatMoney(transaction.price, transaction.currency, 6)}</td>
            <td className="num py-1.5 pr-3 text-right text-terminal-muted">{formatMoney(transaction.fees, transaction.currency)}</td>
            <td className={cn('num py-1.5 pr-3 text-right', closesExposure ? toneClass(transaction.realised_pnl) : 'text-terminal-muted')}>{closesExposure ? `${formatSignedFixed(transaction.realised_pnl ?? null, 2)} ${transaction.currency}` : '—'}</td>
            <td className="max-w-[200px] truncate py-1.5 pr-3 text-terminal-muted">{transaction.notes ?? '—'}</td>
            {onDelete ? <td className="py-1.5 text-right"><Button size="sm" variant="danger" icon="trash" loading={deleting === transaction.id} onClick={() => onDelete(transaction)} aria-label={`Delete ${intentLabel(intent)} ${transaction.symbol}`}>Delete</Button></td> : null}
          </tr>;
        })}</tbody>
      </table>
    </div>
  );
}
