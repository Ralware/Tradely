import { ChartCandlestick, RefreshCw, PanelRightClose, CircleX } from 'lucide-react';
import { Link } from 'react-router-dom';
import type { Position, PositionDetailResponse } from '../../types/api';
import { formatMoney, formatNumber, formatPercent } from '../../utils/format';
import { instrumentPath } from '../../utils/navigation';
import { Badge } from '../common/Badge';
import { Button } from '../common/Button';
import { EmptyState, ErrorState, LoadingPanel, Notice } from '../common/States';
import { PositionChart } from './PositionChart';
import { directionOf, directionLabel, positionIdentity, positionLabels } from '../../utils/positionTerminology';
import { TransactionsTable } from '../tables/TransactionsTable';
import type { PositionValuation } from '../../utils/portfolioValuation';

function profitTone(value?: number | null) {
  if (!value) return undefined;
  return value > 0 ? 'positive' : 'negative';
}

function Metric({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: string }) {
  return <div>
    <dt>{label}</dt>
    <dd data-tone={tone}>
      <span>{value}</span>
      {hint ? <span>{hint}</span> : null}
    </dd>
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
  if (loading && !detail) return <LoadingPanel label="Loading Position Detail" />;
  if (error && !detail) return <ErrorState message={error} onRetry={onReload} />;
  if (!detail) return <EmptyState title="No Position Selected" description="Select an open position to view its FIFO accounting and price chart." />;

  const position = detail.position;
  const currency = position.currency;
  const direction = directionOf(position);
  const price = mark?.price ?? null;
  const valuation = mark?.valuation;
  const marketValue = valuation?.marketValue ?? null;
  const unrealized = valuation?.unrealizedPnl ?? null;

  return <div className="position-detail">
    <header>
      <div className="position-identity">
        <h3>{position.symbol}</h3>
        <Badge>{directionLabel(direction)}</Badge>
        <span>{position.name}</span>
      </div>
      <div className="actions">
        <Link to={instrumentPath({ instrument_id: position.instrument_id, market: position.market })}><ChartCandlestick aria-hidden="true" />Analysis</Link>
        <Button onClick={onReload} loading={refreshing}><RefreshCw aria-hidden="true" />Refresh</Button>
        {onClosePosition ? <Button onClick={() => onClosePosition(position)}><CircleX aria-hidden="true" />Close {directionLabel(direction)}</Button> : null}
        <Button onClick={onClose} aria-label="Hide Position Details"><PanelRightClose aria-hidden="true" />Hide Details</Button>
      </div>
    </header>
    {error ? <Notice tone="warning">Showing the last available position details. {error}</Notice> : null}
    <dl className="position-mark">
        <Metric label={positionLabels.size} value={formatNumber(position.absolute_quantity ?? Math.abs(position.quantity), 8)} />
        <Metric label={positionLabels.averageEntry} value={formatMoney(position.average_entry_price ?? position.average_cost, currency, 6)} />
        <Metric label={positionLabels.marketPrice} value={formatMoney(price, currency, 6)} hint={mark?.quoteStatus ?? 'Unavailable'} />
        <Metric label={positionLabels.currentNotional} value={formatMoney(marketValue, currency)} />
    </dl>
    <div className="position-breakdown">
      <dl>
        <Metric tone={profitTone(unrealized)} label={positionLabels.unrealized} value={unrealized === null ? 'Unavailable' : formatMoney(unrealized, currency)} />
        <Metric tone={profitTone(valuation?.returnPct)} label={positionLabels.unrealizedReturn} value={formatPercent(valuation?.returnPct ?? null, 2, true)} />
        <Metric tone={profitTone(position.realised_pnl)} label={positionLabels.realized} value={formatMoney(position.realised_pnl, currency)} />
      </dl>
      <dl>
        <Metric label={positionLabels.entryNotional} value={formatMoney(position.entry_notional ?? null, currency)} />
        <Metric label={positionLabels.totalOpened} value={formatNumber(position.total_opened ?? null, 8)} />
        <Metric label={positionLabels.totalClosed} value={formatNumber(position.total_closed ?? null, 8)} />
      </dl>
      <dl>
        <Metric label={positionLabels.entryFees} value={formatMoney(position.entry_fees ?? null, currency)} />
        <Metric label={positionLabels.exitFees} value={formatMoney(position.exit_fees ?? null, currency)} />
        <Metric label={positionLabels.totalFees} value={formatMoney(position.fees_total, currency)} />
      </dl>
    </div>
    <div><h4>Price Chart</h4>
      {detail.candle_error ? <p>{detail.candle_error}</p> : null}
      <PositionChart key={positionIdentity(position)} candles={detail.candles} transactions={detail.transactions} marketPrice={mark?.live ? price : null} />
    </div>
    <div>
      <h4>{position.symbol} transactions</h4>
      <TransactionsTable transactions={detail.transactions} />
    </div>
  </div>;
}
