import { Link } from 'react-router-dom';
import type { Position, PositionDetailResponse } from '../../types/api';
import { cn, formatMoney, formatNumber, formatPercent, toneForNumber } from '../../utils/format';
import { instrumentPath } from '../../utils/navigation';
import { Badge } from '../common/Badge';
import { Button } from '../common/Button';
import { EmptyState, ErrorState, LoadingPanel, Notice } from '../common/States';
import { PositionChart } from './PositionChart';
import { directionOf, directionLabel, positionIdentity, positionLabels } from '../../utils/positionTerminology';
import { TransactionsTable } from '../tables/TransactionsTable';
import type { PositionValuation } from '../../utils/portfolioValuation';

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
export function PositionDetailPanel({ detail, loading, refreshing, error, onReload, onClose, onClosePosition, mark }: {
  detail: PositionDetailResponse | null;
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  onReload: () => void;
  onClose: () => void;
  onClosePosition?: (position: Position) => void;
  mark?: { live: boolean; price: number | null; quoteStatus: string; valuation: PositionValuation | null };
}) {
  if (loading && !detail) return <LoadingPanel label="Loading Position Detail" rows={5} />;
  if (error && !detail) return <ErrorState message={error} onRetry={onReload} />;
  if (!detail) return <EmptyState title="No Position Selected" description="Select an open position to view its FIFO accounting and price chart." icon="portfolio" />;

  const position = detail.position;
  const currency = position.currency;
  const direction = directionOf(position);
  const isShort = direction === 'SHORT';
  const price = mark?.price ?? null;
  const valuation = mark?.valuation;
  const marketValue = valuation?.marketValue ?? null;
  const unrealized = valuation?.unrealizedPnl ?? null;

  return <div className="space-y-3">
    <header className="flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0"><div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold text-terminal-text">{position.symbol}</h3>
        <Badge tone={isShort ? 'negative' : 'positive'}>{directionLabel(direction)}</Badge>
        <span className="truncate text-2xs text-terminal-muted">{position.name}</span>
      </div></div>
      <div className="flex flex-wrap items-center gap-1.5">
        <Link to={instrumentPath({ instrument_id: position.instrument_id, market: position.market })}><Button size="sm" variant="ghost" icon="external">Analysis</Button></Link>
        <Button size="sm" icon="refresh" onClick={onReload} loading={refreshing}>Refresh</Button>
        {onClosePosition ? <Button size="sm" variant="primary" onClick={() => onClosePosition(position)}>Close {directionLabel(direction)}</Button> : null}
        <Button size="sm" variant="ghost" onClick={onClose} aria-label="Hide Position Details">Hide Details</Button>
      </div>
    </header>
    {error ? <Notice tone="warning">Showing the last available position details. {error}</Notice> : null}

    <div className="grid grid-cols-2 gap-y-2 sm:grid-cols-3 xl:grid-cols-6">
      <Metric label={positionLabels.size} value={formatNumber(position.absolute_quantity ?? Math.abs(position.quantity), 8)} />
      <Metric label={positionLabels.averageEntry} value={formatMoney(position.average_entry_price ?? position.average_cost, currency, 6)} />
      <Metric label={positionLabels.entryNotional} value={formatMoney(position.entry_notional ?? null, currency)} />
      <Metric label={positionLabels.marketPrice} value={formatMoney(price, currency, 6)} hint={mark?.quoteStatus ?? 'Unavailable'} />
      <Metric label={positionLabels.currentNotional} value={formatMoney(marketValue, currency)} />
      <Metric label={positionLabels.unrealized} value={unrealized === null ? 'Unavailable' : formatMoney(unrealized, currency)} tone={toneClass(unrealized)} />
      <Metric label={positionLabels.unrealizedReturn} value={formatPercent(valuation?.returnPct ?? null, 2, true)} />
      <Metric label={positionLabels.realized} value={formatMoney(position.realised_pnl, currency)} tone={toneClass(position.realised_pnl)} />
      <Metric label={positionLabels.totalOpened} value={formatNumber(position.total_opened ?? null, 8)} />
      <Metric label={positionLabels.totalClosed} value={formatNumber(position.total_closed ?? null, 8)} />
      <Metric label={positionLabels.entryFees} value={formatMoney(position.entry_fees ?? null, currency)} />
      <Metric label={positionLabels.exitFees} value={formatMoney(position.exit_fees ?? null, currency)} />
      <Metric label={positionLabels.totalFees} value={formatMoney(position.fees_total, currency)} />
    </div>

    <div><p className="mb-1 text-2xs font-medium tracking-wide text-terminal-muted">Price Chart</p>
      {detail.candle_error ? <p className="mb-1 text-2xs text-terminal-amber">{detail.candle_error}</p> : null}
      <PositionChart key={positionIdentity(position)} candles={detail.candles} transactions={detail.transactions} marketPrice={mark?.live ? price : null} />
    </div>

    <div>
      <h4 className="mb-1 text-2xs font-medium text-terminal-muted">{positionLabels.history}</h4>
      <TransactionsTable transactions={detail.transactions} />
    </div>
  </div>;
}
