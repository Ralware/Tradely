import { useEffect, useMemo, useRef, useState } from 'react';
import { useApi } from '../hooks/useApi';
import { useQuotes } from '../hooks/useQuotes';
import { portfolioService } from '../services/portfolioService';
import type { AddTransactionResponse, Position, Transaction } from '../types/api';
import { Button } from '../components/common/Button';
import { Card } from '../components/common/Card';
import { ErrorState, LoadingPanel, Notice } from '../components/common/States';
import { TransactionsTable } from '../components/tables/TransactionsTable';
import { PositionDetailPanel } from '../components/portfolio/PositionDetailPanel';
import { TransactionForm } from '../components/portfolio/TransactionForm';
import { formatNumber, formatPercent, formatSignedFixed, toneForNumber } from '../utils/format';
import { quoteLabel } from '../utils/quotes';

function messageOf(error: unknown): string { return error instanceof Error ? error.message : 'Request failed'; }
function intentLabel(transaction: Transaction): string {
  const intent = transaction.intent ?? transaction.side;
  return intent === 'BUY' ? 'Long entry' : intent === 'SELL' ? 'Long close' : intent === 'SELL_SHORT' ? 'Short entry' : 'Short close';
}
function tone(value: number | null | undefined): string {
  const current = toneForNumber(value);
  return current === 'positive' ? 'text-terminal-green' : current === 'negative' ? 'text-terminal-red' : 'text-terminal-muted';
}
function Metric({ label, value, className = '' }: { label: string; value: string; className?: string }) {
  return <div className="rounded-lg border border-terminal-border bg-terminal-surface px-4 py-3"><div className="text-xs text-terminal-muted">{label}</div><div className={`num mt-1 text-xl font-semibold ${className || 'text-terminal-text'}`}>{value}</div></div>;
}
function SideBadge({ side }: { side: Position['position_side'] }) {
  return <span className={side === 'SHORT' ? 'rounded bg-red-500/15 px-2 py-1 text-2xs font-semibold text-terminal-red' : 'rounded bg-emerald-500/15 px-2 py-1 text-2xs font-semibold text-terminal-green'}>{side ?? 'UNPRICED'}</span>;
}

export function PortfolioPage() {
  const positions = useApi((signal, { force }) => portfolioService.getPositions(signal, force), [], { keepPreviousData: true, getCachedData: () => portfolioService.getCachedPositions() });
  const transactions = useApi((signal, { force }) => portfolioService.getTransactions(signal, force), [], { keepPreviousData: true, getCachedData: () => portfolioService.getCachedTransactions() });
  const positionRows = positions.data?.positions ?? [];
  const positionRefs = useMemo(() => positionRows.map((p) => ({ instrument_id: p.instrument_id, symbol: p.symbol, market: p.market, exchange: p.exchange, currency: p.currency })), [positionRows]);
  const { quotes, refresh: refreshQuotes } = useQuotes(positionRefs);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detailsHidden, setDetailsHidden] = useState(false);
  const detail = useApi((signal, { force }) => portfolioService.getPositionDetail(selectedId ?? '', signal, { force }), [selectedId], { enabled: Boolean(selectedId), keepPreviousData: true, keepPreviousDataKey: selectedId, getCachedData: () => selectedId ? portfolioService.getCachedPositionDetail(selectedId) : null });
  const [deleting, setDeleting] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [closeRequest, setCloseRequest] = useState<{ position: Position; requestId: number } | null>(null);
  const closeRequestId = useRef(0);
  const lastValuationRefresh = useRef(0);
  const quoteSignature = [...quotes.values()].map((quote) => `${quote.instrument_id}:${quote.price}:${quote.retrieved_at}`).join('|');

  useEffect(() => {
    if (!quoteSignature || Date.now() - lastValuationRefresh.current < 8000) return;
    lastValuationRefresh.current = Date.now();
    portfolioService.invalidateValuations();
    positions.revalidate();
    // Live values are sourced from the shared quote hub; this refresh only asks the backend for a coherent valuation snapshot.
  }, [quoteSignature]);
  useEffect(() => {
    if (!positionRows.length) { setSelectedId(null); return; }
    if (!detailsHidden && (!selectedId || !positionRows.some((row) => row.instrument_id === selectedId))) setSelectedId(positionRows[0].instrument_id);
  }, [positionRows, selectedId, detailsHidden]);

  function reloadPortfolio() { positions.reload(); transactions.reload(); detail.reload(); refreshQuotes(); }
  function handleRecorded(saved: AddTransactionResponse, savedMessage: string) { setError(null); setMessage(savedMessage); if (saved.position) { setDetailsHidden(false); setSelectedId(saved.position.instrument_id); } reloadPortfolio(); }
  async function deleteTransaction(transaction: Transaction) {
    if (!window.confirm(`Delete the ${intentLabel(transaction)} for ${transaction.symbol}? The ledger will be revalidated.`)) return;
    setDeleting(transaction.id); setError(null);
    try { await portfolioService.deleteTransaction(transaction.id); setMessage(`${intentLabel(transaction)} ${transaction.symbol} deleted; ledger revalidated`); reloadPortfolio(); }
    catch (caught) { setError(messageOf(caught)); } finally { setDeleting(null); }
  }
  function selectPosition(position: Position) { setDetailsHidden(false); setSelectedId(position.instrument_id); }
  function startClosePosition(position: Position) { setDetailsHidden(false); setSelectedId(position.instrument_id); closeRequestId.current += 1; setCloseRequest({ position, requestId: closeRequestId.current }); }

  const summary = positions.data?.summary;
  const totals = summary?.currencies ?? [];
  const gross = totals.reduce((sum, item) => sum + (item.gross_market_value ?? item.market_value ?? 0), 0);
  const unrealized = totals.reduce((sum, item) => sum + (item.unrealized_pnl ?? 0), 0);
  const realized = totals.reduce((sum, item) => sum + (item.realized_pnl ?? 0), 0);
  const connected = positionRows.length === 0 || [...quotes.values()].some((quote) => quote.price !== null && quote.freshness !== 'unavailable');

  return <div className="app-page">
    <div className="mb-4 flex items-center justify-between gap-3"><div><h1 className="text-2xl font-semibold tracking-tight">Portfolio</h1><p className="mt-1 text-xs text-terminal-muted">Manual directional exposure tracker · FIFO ledger · no order execution</p></div><div className="flex items-center gap-3 text-xs"><span className={connected ? 'text-terminal-green' : 'text-terminal-amber'}>● {connected ? 'Connected' : 'Data unavailable'}</span><Button size="sm" icon="refresh" onClick={reloadPortfolio}>Refresh</Button></div></div>
    {message ? <Notice tone="positive" className="mb-3">{message}</Notice> : null}
    {error ? <Notice tone="negative" className="mb-3">{error}</Notice> : null}
    <div className="mb-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><Metric label="Gross exposure" value={totals.length ? formatNumber(gross, 2) : '—'} /><Metric label="Unrealized P&L" value={totals.length ? formatSignedFixed(unrealized, 2) : '—'} className={tone(unrealized)} /><Metric label="Realized P&L" value={totals.length ? formatSignedFixed(realized, 2) : '—'} className={tone(realized)} /><Metric label="Open positions" value={String(positionRows.length)} /></div>
    <Card className="mb-3" title="Open positions" actions={<span className="text-xs text-terminal-muted">{positionRows.length} positions</span>}>
      {positions.loading && !positions.data ? <LoadingPanel label="Loading positions" rows={4} /> : positions.error ? <ErrorState message={positions.error} onRetry={positions.reload} /> : positionRows.length ? <div className="space-y-1">{positionRows.map((position) => { const quote = quotes.get(position.instrument_id) ?? position.quote; const live = quote?.price ?? position.current_price; return <div key={position.instrument_id} className="grid gap-3 border-b border-terminal-borderSoft py-3 last:border-0 md:grid-cols-[1.4fr_1fr_1fr_1fr_auto] md:items-center"><button type="button" className="text-left" onClick={() => selectPosition(position)}><div className="flex items-center gap-2 font-semibold">{position.symbol} <SideBadge side={position.position_side ?? position.direction} /></div><div className="mt-1 text-2xs text-terminal-muted">{position.currency} · {quote ? quoteLabel(quote) : 'Quote unavailable'}</div></button><div><div className="text-2xs text-terminal-muted">Average entry</div><div className="num">{formatNumber(position.average_cost, 4)}</div></div><div><div className="text-2xs text-terminal-muted">Live price</div><div className="num">{live == null ? 'Unavailable' : formatNumber(live, 4)}</div></div><div><div className="text-2xs text-terminal-muted">Unrealized P&L</div><div className={`num font-semibold ${tone(position.unrealized_pnl)}`}>{position.unrealized_pnl == null ? 'Unavailable' : formatSignedFixed(position.unrealized_pnl, 2)} <span className="text-2xs">({formatPercent(position.return_pct, 2, true)})</span></div></div><Button size="sm" variant="secondary" onClick={() => startClosePosition(position)}>Close</Button></div>; })}</div> : <div className="py-8 text-center text-sm text-terminal-muted">No open positions. Use the Long/Short entry panel below to begin tracking exposure.</div>}
    </Card>
    <div className="grid gap-3 xl:grid-cols-12"><div className="xl:col-span-5"><TransactionForm positions={positionRows} onRecorded={handleRecorded} closeRequest={closeRequest} /></div><Card className="xl:col-span-7" title="Position details" actions={selectedId ? <span className="text-xs text-terminal-muted">{selectedId}</span> : null}><PositionDetailPanel detail={detail.data} loading={detail.loading} error={detail.error} onReload={detail.reload} onClose={() => { setDetailsHidden(true); setSelectedId(null); }} onClosePosition={startClosePosition} /></Card></div>
    <Card className="mt-3" title="Position history" actions={<span className="text-xs text-terminal-muted">{transactions.data?.transactions.length ?? 0} ledger rows</span>}>{transactions.loading && !transactions.data ? <LoadingPanel label="Loading history" rows={4} /> : transactions.error ? <ErrorState message={transactions.error} onRetry={transactions.reload} /> : <TransactionsTable transactions={transactions.data?.transactions ?? []} onDelete={(transaction) => void deleteTransaction(transaction)} deleting={deleting} />}</Card>
  </div>;
}
