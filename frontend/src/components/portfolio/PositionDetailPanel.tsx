import { Link } from 'react-router-dom';
import type { Position, PositionDetailResponse, Quote, Transaction } from '../../types/api';
import { cn, formatDateTime, formatMoney, formatNumber, formatPercent, formatSignedFixed, toneForNumber } from '../../utils/format';
import { instrumentPath } from '../../utils/navigation';
import { Badge } from '../common/Badge';
import { Button } from '../common/Button';
import { EmptyState, ErrorState, LoadingPanel } from '../common/States';
import { PositionChart } from './PositionChart';
import { isLiveValuationQuote } from '../../utils/quoteQuality';
import { valuePositionAtPrice } from '../../utils/portfolioValuation';

function toneClass(value: number | null | undefined): string {
  const tone = toneForNumber(value);
  return tone === 'positive' ? 'text-terminal-green' : tone === 'negative' ? 'text-terminal-red' : 'text-terminal-muted';
}
function Metric({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: string }) {
  return <div className="min-w-0 border-l border-terminal-borderSoft pl-2 first:border-l-0 first:pl-0">
    <p className="truncate text-2xs text-terminal-muted">{label}</p>
    <p className={cn('num mt-0.5 truncate text-xs font-semibold', tone ?? 'text-terminal-text')}>{value}</p>
    {hint ? <p className="mt-0.5 truncate text-2xs text-terminal-muted">{hint}</p> : null}
  </div>;
}
function HistoryTable({ title, rows, empty }: { title: string; rows: Transaction[]; empty: string }) {
  return <div className="min-w-0">
    <p className="mb-1 text-2xs font-medium tracking-wide text-terminal-muted">{title}</p>
    {rows.length === 0 ? <p className="rounded-md border border-dashed border-terminal-border px-2 py-3 text-center text-2xs text-terminal-muted">{empty}</p> :
      <div className="max-h-52 overflow-auto"><table className="w-full min-w-[420px] border-collapse text-2xs">
        <thead><tr className="border-b border-terminal-border text-left text-terminal-muted">
          <th className="py-1 pr-2 font-medium">Time</th><th className="py-1 pr-2 font-medium">Action</th>
          <th className="py-1 pr-2 text-right font-medium">Notional</th><th className="py-1 pr-2 text-right font-medium">Quantity</th>
          <th className="py-1 pr-2 text-right font-medium">Price</th><th className="py-1 pr-2 text-right font-medium">Fees</th>
          <th className="py-1 text-right font-medium">{title === 'Long Entries' ? 'Unit Cost' : 'Realized P&L'}</th>
        </tr></thead><tbody>{rows.map((row) => {
          const intent = row.intent ?? row.side;
          return <tr key={row.id} className="border-b border-terminal-borderSoft last:border-0">
            <td className="num py-1 pr-2 text-terminal-muted">{formatDateTime(row.trade_time)}</td>
            <td className="py-1 pr-2 text-terminal-muted">{intent === 'SELL_SHORT' ? 'Short' : intent === 'BUY_TO_COVER' ? 'Cover' : intent === 'SELL' ? 'Close Long' : 'Long'}</td>
            <td className="num py-1 pr-2 text-right">{formatMoney(row.amount ?? row.quantity * row.price, row.currency)}</td>
            <td className="num py-1 pr-2 text-right">{formatNumber(row.quantity, 8)}</td>
            <td className="num py-1 pr-2 text-right">{formatMoney(row.price, row.currency, 6)}</td>
            <td className="num py-1 pr-2 text-right text-terminal-muted">{formatMoney(row.fees, row.currency)}</td>
            <td className={cn('num py-1 text-right font-medium', title === 'Long Entries' ? 'text-terminal-text' : toneClass(row.realised_pnl))}>
              {title === 'Long Entries' ? formatMoney(row.unit_cost ?? null, row.currency, 6) : `${formatSignedFixed(row.realised_pnl ?? null, 2)} ${row.currency}`}
            </td>
          </tr>;
        })}</tbody>
      </table></div>}
  </div>;
}

export function PositionDetailPanel({ detail, loading, error, onReload, onClose, onClosePosition, quote }: {
  detail: PositionDetailResponse | null;
  loading: boolean;
  error: string | null;
  onReload: () => void;
  onClose: () => void;
  onClosePosition?: (position: Position) => void;
  quote?: Quote | null;
}) {
  if (loading && !detail) return <LoadingPanel label="Loading Position Detail" rows={5} />;
  if (error && !detail) return <ErrorState message={error} onRetry={onReload} />;
  if (!detail) return <EmptyState title="No Position Selected" description="Select an open position to view its FIFO accounting and price chart." icon="portfolio" />;

  const position = detail.position;
  const currency = position.currency;
  const totals = detail.totals;
  const isShort = position.position_side === 'SHORT' || position.quantity < 0;
  const candidateQuote = quote ?? position.quote;
  const compatibleQuote = candidateQuote?.instrument_id === position.instrument_id
    && candidateQuote.currency === currency
    && candidateQuote.price !== null
    && Number.isFinite(candidateQuote.price)
    && candidateQuote.price > 0
    ? candidateQuote
    : null;
  const quoteIsLive = Boolean(compatibleQuote
    && isLiveValuationQuote(compatibleQuote)
    && ['open', '24/7', '24/7 market'].includes(compatibleQuote.market_status.toLowerCase()));
  const usableLastPrice = compatibleQuote?.price ?? null;
  const price = quoteIsLive ? usableLastPrice : position.current_price ?? usableLastPrice;
  const liveValuation = quoteIsLive && price !== null
    ? valuePositionAtPrice(position, price)
    : null;
  const marketValue = liveValuation?.marketValue ?? position.market_value ?? null;
  const unrealized = liveValuation?.unrealizedPnl ?? position.unrealized_pnl ?? null;
  const priceHint = quoteIsLive
    ? 'Verified live quote'
    : position.current_price !== null
      ? 'Snapshot valuation'
    : usableLastPrice !== null
      ? candidateQuote?.error
        ? 'Last quote · refresh failed'
        : candidateQuote?.market_status === 'closed'
        ? 'Last quote · market closed'
        : candidateQuote?.freshness === 'delayed' || candidateQuote?.freshness === 'eod'
          ? 'Last quote · delayed'
          : candidateQuote?.freshness === 'stale' || candidateQuote?.freshness === 'cached' || candidateQuote?.freshness === 'historical'
            ? 'Last quote · stale'
          : 'Last quote · not verified'
      : undefined;
  const estimated = !quoteIsLive && position.current_price === null && usableLastPrice !== null;
  const shortHistory = detail.short_history ?? detail.transactions.filter((row) => row.intent === 'SELL_SHORT' || row.intent === 'BUY_TO_COVER');
  const entryHistory = isShort ? shortHistory.filter((row) => row.intent === 'SELL_SHORT') : detail.purchase_history;
  const exitHistory = isShort ? shortHistory.filter((row) => row.intent === 'BUY_TO_COVER') : detail.sale_history;

  return <div className="space-y-3">
    <header className="flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0"><div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold text-terminal-text">{position.symbol}</h3>
        <Badge tone={isShort ? 'negative' : 'positive'}>{isShort ? 'Short' : 'Long'}</Badge>
        <span className="truncate text-2xs text-terminal-muted">{position.name}</span>
      </div></div>
      <div className="flex flex-wrap items-center gap-1.5">
        <Link to={instrumentPath({ instrument_id: position.instrument_id, market: position.market })}><Button size="sm" variant="ghost" icon="external">Analysis</Button></Link>
        <Button size="sm" icon="refresh" onClick={onReload}>Refresh</Button>
        {onClosePosition ? <Button size="sm" variant="primary" onClick={() => onClosePosition(position)}>Close Position</Button> : null}
        <Button size="sm" variant="ghost" onClick={onClose} aria-label="Hide Position Details">Hide Details</Button>
      </div>
    </header>

    {position.valuation_error ? <p className="text-2xs text-terminal-amber">{position.valuation_error}</p> : null}
    <div className="grid grid-cols-2 gap-y-2 sm:grid-cols-3 xl:grid-cols-6">
      <Metric label="Open Quantity" value={`${formatNumber(position.absolute_quantity ?? Math.abs(position.quantity), 8)} ${position.symbol}`} />
      <Metric label={isShort ? 'Average Opening Proceeds' : 'Average Cost'} value={formatMoney(position.average_cost, currency, 6)} hint="Per asset unit" />
      <Metric label={isShort ? 'Remaining Proceeds Basis' : 'Remaining Cost Basis'} value={formatMoney(position.cost_basis, currency)} hint={`${position.lot_count} open lots`} />
      <Metric label="Current Price" value={price === null ? 'Unavailable' : formatMoney(price, currency, 6)} hint={priceHint} />
      <Metric label="Market Value" value={marketValue === null ? 'Unavailable' : formatMoney(marketValue, currency)} hint={estimated ? 'Indicative · last quote' : undefined} />
      <Metric label="Unrealized P&L" value={unrealized === null ? 'Unavailable' : `${formatSignedFixed(unrealized, 2)} ${currency} (${formatPercent(liveValuation?.returnPct ?? position.return_pct, 2, true)})`} hint={estimated ? 'Indicative · last quote' : undefined} tone={toneClass(unrealized)} />
      <Metric label={isShort ? 'Total Covered' : 'Total Bought'} value={`${formatNumber(totals.total_bought, 8)} ${position.symbol}`} />
      <Metric label={isShort ? 'Total Shorted' : 'Total Sold'} value={`${formatNumber(totals.total_sold, 8)} ${position.symbol}`} />
      <Metric label="Realized P&L" value={`${formatSignedFixed(totals.realised_pnl, 2)} ${currency}`} tone={toneClass(totals.realised_pnl)} />
      <Metric label="Buy Fees" value={formatMoney(totals.buy_fees, currency)} />
      <Metric label="Sell Fees" value={formatMoney(totals.sell_fees, currency)} />
      <Metric label="Total Fees" value={formatMoney(totals.fees_total, currency)} />
    </div>

    <div><p className="mb-1 text-2xs font-medium tracking-wide text-terminal-muted">Price Chart</p>
      {detail.candle_error ? <p className="mb-1 text-2xs text-terminal-amber">{detail.candle_error}</p> : null}
      <PositionChart candles={detail.candles} />
    </div>

    <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
      {isShort ? <HistoryTable title="Short Entries" rows={entryHistory} empty="No short entries recorded" /> : <HistoryTable title="Long Entries" rows={entryHistory} empty="No long entries recorded" />}
      <HistoryTable title={isShort ? 'Short Closes' : 'Long Closes'} rows={exitHistory} empty="No closes recorded" />
    </div>

    {detail.remaining_lots.length > 0 ? <div>
      <p className="mb-1 text-2xs font-medium tracking-wide text-terminal-muted">Remaining FIFO Lots</p>
      <div className="overflow-x-auto"><table className="w-full min-w-[540px] border-collapse text-2xs">
        <thead><tr className="border-b border-terminal-border text-left text-terminal-muted">
          <th className="py-1 pr-2 font-medium">Opened</th><th className="py-1 pr-2 text-right font-medium">Original Quantity</th>
          <th className="py-1 pr-2 text-right font-medium">Remaining Quantity</th><th className="py-1 pr-2 text-right font-medium">{isShort ? 'Unit Proceeds' : 'Unit Cost'}</th>
          <th className="py-1 text-right font-medium">Remaining Basis</th>
        </tr></thead><tbody>{detail.remaining_lots.map((lot) => <tr key={lot.transaction_id} className="border-b border-terminal-borderSoft last:border-0">
          <td className="num py-1 pr-2 text-terminal-muted">{formatDateTime(lot.acquired_at)}</td>
          <td className="num py-1 pr-2 text-right">{formatNumber(lot.original_quantity, 8)}</td>
          <td className="num py-1 pr-2 text-right">{formatNumber(lot.remaining_quantity, 8)}</td>
          <td className="num py-1 pr-2 text-right">{formatMoney(isShort ? lot.unit_proceeds ?? lot.unit_cost : lot.unit_cost, currency, 6)}</td>
          <td className="num py-1 text-right">{formatMoney(lot.remaining_cost_basis, currency)}</td>
        </tr>)}</tbody>
      </table></div>
    </div> : null}
  </div>;
}
