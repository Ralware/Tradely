import { CircleX, RefreshCw, Plus, PanelRightOpen, History, Trash2 } from 'lucide-react';
import { useEffectEvent, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { useApi } from "../hooks/useApi";
import { useQuotes } from "../hooks/useQuotes";
import {
  pendingTransactionKey, portfolioService, subscribePendingTransaction, transactionSubmitting,
} from "../services/portfolioService";
import type {
  AddTransactionResponse,
  Position,
  Transaction,
} from "../types/api";
import { Dialog } from "../components/common/Dialog";
import { Badge } from "../components/common/Badge";
import { Button } from "../components/common/Button";
import { PageHeader } from "../components/common/PageHeader";
import { Stat } from "../components/common/Stat";
import { ErrorState, LoadingPanel, Notice } from "../components/common/States";
import { TransactionsTable } from "../components/tables/TransactionsTable";
import { PositionDetailPanel } from "../components/portfolio/PositionDetailPanel";
import { TransactionForm } from "../components/portfolio/TransactionForm";
import {
  formatNumber,
  formatPercent,
  formatMoney,
} from "../utils/format";
import { directionLabel, directionOf, positionActivity, positionIdentity, positionLabels } from "../utils/positionTerminology";
import { isLiveValuationQuote, quoteStatus } from "../utils/quoteQuality";
import { latestValuation } from "../utils/portfolioValuation";
import { ClosePositionDialog } from "../components/portfolio/ClosePositionDialog";

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Request failed";
}
function intentLabel(transaction: Transaction): string {
  const { action, direction } = positionActivity(transaction);
  return `${action} ${directionLabel(direction)}`;
}
function SideBadge({ side }: { side: Position["position_side"] }) {
  return (
    <Badge>
      {side ? directionLabel(side) : "Unavailable"}
    </Badge>
  );
}

export function PortfolioPage() {
  const positions = useApi(
    (signal, { force }) => portfolioService.getPositions(signal, force),
    [],
    {
      keepPreviousData: true,
      getCachedData: () => portfolioService.getCachedPositions(),
    },
  );
  const transactions = useApi(
    (signal, { force }) => portfolioService.getTransactions(signal, force),
    [],
    {
      keepPreviousData: true,
      getCachedData: () => portfolioService.getCachedTransactions(),
    },
  );
  const [recorded, setRecorded] = useState<Pick<AddTransactionResponse, "positions" | "summary"> | null>(null);
  const snapshot = recorded && recorded.summary.ledger_revision > (positions.data?.summary?.ledger_revision ?? -1)
    ? recorded : positions.data;
  const positionRows = useMemo(() => snapshot?.positions ?? [], [snapshot?.positions]);
  const positionRefs = useMemo(
    () =>
      positionRows.map((p) => ({
        instrument_id: p.instrument_id,
        symbol: p.symbol,
        market: p.market,
        exchange: p.exchange,
        currency: p.currency,
        activePortfolio: true,
      })),
    [positionRows],
  );
  const { quotes, refresh: refreshQuotes } = useQuotes(positionRefs);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selectedPosition = positionRows.find((position) => positionIdentity(position) === selectedId);
  const [detailsHidden, setDetailsHidden] = useState(false);
  const detail = useApi(
    (signal, { force }) =>
      portfolioService.getPositionDetail(selectedPosition?.instrument_id ?? "", signal, { force, direction: selectedPosition && directionOf(selectedPosition) }),
    [selectedId],
    {
      enabled: Boolean(selectedPosition),
      keepPreviousData: true,
      keepPreviousDataKey: selectedId,
      getCachedData: () =>
        selectedPosition
          ? portfolioService.getCachedPositionDetail(selectedPosition.instrument_id, undefined, directionOf(selectedPosition))
          : null,
    },
  );
  const [pendingDelete, setPendingDelete] = useState<Transaction | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [closePosition, setClosePosition] = useState<Position | null>(null);
  const [closeOpen, setCloseOpen] = useState(false);
  const pendingKey = useSyncExternalStore(subscribePendingTransaction, pendingTransactionKey);
  const submitting = useSyncExternalStore(subscribePendingTransaction, transactionSubmitting);
  const [checkingSubmission, setCheckingSubmission] = useState(false);
  const [recoveryMessage, setRecoveryMessage] = useState<string | null>(null);
  const [, tickValuationClock] = useState(0);
  useEffect(() => {
    if (!positionRows.length) {
      setSelectedId(null);
      return;
    }
    if (
      !detailsHidden &&
      (!selectedId ||
        !positionRows.some((row) => positionIdentity(row) === selectedId))
    )
      setSelectedId(positionIdentity(positionRows[0]));
  }, [positionRows, selectedId, detailsHidden]);

  function reloadPortfolio() {
    positions.reload();
    transactions.reload();
    detail.reload();
    refreshQuotes();
  }
  async function recoverSubmission(key: string, cancel = false) {
    setCheckingSubmission(true);
    setRecoveryMessage(null);
    try {
      const outcome = await portfolioService.recoverTransaction(key, cancel);
      if (outcome.status === "confirmed") {
        setMessage(`Transaction #${outcome.transaction_id} was confirmed in the ledger.`);
        reloadPortfolio();
      } else if (outcome.status === "cancelled") {
        setRecoveryMessage("The previous submission was cancelled before it committed.");
      } else {
        setRecoveryMessage("The transaction outcome is uncertain. Check again or cancel the submission before recording another.");
      }
    } catch (caught) {
      setRecoveryMessage(messageOf(caught));
    } finally {
      setCheckingSubmission(false);
    }
  }
  const recoverPending = useEffectEvent((key: string) => void recoverSubmission(key));
  useEffect(() => {
    if (pendingKey && !submitting) recoverPending(pendingKey);
  }, [pendingKey, submitting]);
  function handleRecorded(saved: AddTransactionResponse, savedMessage: string) {
    setError(null);
    setMessage(savedMessage);
    setRecorded({ positions: saved.positions, summary: saved.summary });
    setCloseOpen(false);
    if (saved.position) {
      setDetailsHidden(false);
      setSelectedId(positionIdentity(saved.position));
    }
    reloadPortfolio();
  }
  async function deleteTransaction(transaction: Transaction) {
    setDeleting(transaction.id);
    setError(null);
    try {
      await portfolioService.deleteTransaction(transaction.id);
      setMessage(
        `${intentLabel(transaction)} ${transaction.symbol} deleted; ledger revalidated`,
      );
      reloadPortfolio();
      setDeleteOpen(false);
    } catch (caught) {
      setError(messageOf(caught));
    } finally {
      setDeleting(null);
    }
  }
  function selectPosition(position: Position) {
    setDetailsHidden(false);
    setSelectedId(positionIdentity(position));
  }
  function startClosePosition(position: Position) {
    setError(null);
    setClosePosition(position);
    setCloseOpen(true);
  }

  const summary = snapshot?.summary;
  const valuationClock = Date.now();
  let nextExpiry = Infinity;
  const marks = positionRows.map((position) => {
    const quote = quotes.get(position.instrument_id) ?? position.quote;
    const price = quote &&
      quote.instrument_id === position.instrument_id &&
      quote.currency === position.currency &&
      quote.price !== null && Number.isFinite(quote.price) && quote.price > 0
      ? quote.price
      : null;
    const live = Boolean(quote && price !== null && isLiveValuationQuote(quote, valuationClock));
    if (live && quote?.valuation_expires_at) nextExpiry = Math.min(nextExpiry, Date.parse(quote.valuation_expires_at));
    const status = quoteStatus(quote, live);
    const valuation = live && price !== null
      ? latestValuation(position, price, quote?.price_decimal)
      : null;
    const pnl = valuation?.unrealizedPnl ?? null;
    return { position, price, live, quoteStatus: status, pnl, valuation };
  });
  useEffect(() => {
    if (!Number.isFinite(nextExpiry)) return;
    const timer = window.setTimeout(() => tickValuationClock((current) => current + 1), Math.max(0, nextExpiry - Date.now() + 1));
    return () => window.clearTimeout(timer);
  }, [nextExpiry]);
  const connected =
    Boolean(summary) && marks.length > 0 && marks.every((mark) => mark.live);
  const factor = summary?.combined_profit_factor;
  const infinite = summary?.profit_factor_result === "infinite";

  return (
    <div className="portfolio">
      <PageHeader title="Portfolio" actions={<>
        <span>
          {positions.refreshing || transactions.refreshing ? "Updating ledger…" : !summary ? "Awaiting ledger" : !marks.length ? "No open positions" : connected ? "Live" : "Partial / Unavailable"}
        </span>
        <Button onClick={reloadPortfolio} loading={positions.refreshing || transactions.refreshing}>
          <RefreshCw aria-hidden="true" />Refresh
        </Button>
      </>} />
      {message ? (
        <Notice tone="positive">
          {message}
        </Notice>
      ) : null}
      {error && !pendingDelete ? (
        <Notice tone="negative">
          {error}
        </Notice>
      ) : null}
      {pendingKey ? (
        <Notice tone="warning">
          <p>{submitting ? "Recording transaction…" : checkingSubmission ? "Checking transaction status…" : recoveryMessage ?? "A transaction is awaiting confirmation."}</p>
          {!submitting ? (
            <div>
              <Button disabled={checkingSubmission} onClick={() => void recoverSubmission(pendingKey)}>Check status</Button>
              <Button disabled={checkingSubmission} onClick={() => void recoverSubmission(pendingKey, true)}>Cancel pending submission</Button>
            </div>
          ) : null}
        </Notice>
      ) : recoveryMessage ? <Notice>{recoveryMessage}</Notice> : null}
      <section
        aria-label="Portfolio performance">
        <div>
          {(
            [
              ["Indian", "INR"],
              ["International", "USD"],
              ["Crypto", "USDT"],
            ] as const
          ).map(([label, currency]) => {
            const market = summary?.markets?.[currency];
            let net = market?.realised_pnl ?? null;
            for (const { position, pnl } of marks) {
              if (position.currency !== currency) continue;
              if (net === null || pnl === null) {
                net = null;
                break;
              }
              net += pnl;
            }
            const pct =
              net !== null && market?.opening_notional
                ? (net * 100) / market.opening_notional
                : null;
            return (
              <Stat
                key={currency}
                label={label}
                value={formatPercent(pct, 2, true)}
                hint={`Total P&L · ${formatMoney(net, currency)}`}
                tabIndex={0}
                title="Total P&L as a percentage of lifetime gross entry notional" />
            );
          })}
        </div>
        <div>
          <Stat
            label="Total Trades Taken"
            value={summary?.total_trades_taken?.toLocaleString() ?? "—"}
            hint="All markets · lifetime" />
          <Stat
            label="Combined Profit Factor"
            value={infinite ? "∞" : (factor?.toFixed(2) ?? "—")}
            hint={
              summary?.profit_factor_status === "incomplete"
                ? "Incomplete · eligible returns only"
                : "Closed trade returns"
            }
            tabIndex={0}
            title="Winning percentage returns divided by absolute losing percentage returns across all markets, without currency conversion" />
        </div>
      </section>
      <section>
        <div>
          <h2>{positionLabels.positions}</h2>
          <div>
            <span>
              {positionRows.length} {positionRows.length === 1 ? "position" : "positions"}
            </span>
          </div>
        </div>
        <div>
          {positions.error && snapshot ? <Notice tone="warning">Showing the last available positions. {positions.error}</Notice> : null}
          {positions.loading && !snapshot ? (
            <LoadingPanel label="Loading positions" />
          ) : positions.error && !snapshot ? (
            <ErrorState message={positions.error} onRetry={positions.reload} />
          ) : positionRows.length ? (
            <div role="region" aria-label="Open positions table" tabIndex={0}>
              <table>
                <colgroup>
                  <col />
                  <col />
                  <col />
                  <col />
                  <col />
                  <col />
                </colgroup>
                <thead><tr>
                  <th scope="col">Instrument</th>
                  <th scope="col">{positionLabels.averageEntry}</th>
                  <th scope="col">{positionLabels.marketPrice}</th>
                  <th scope="col">{positionLabels.currentNotional}</th>
                  <th scope="col">{positionLabels.unrealized}</th>
                  <th scope="col"><span>Position actions</span></th>
                </tr></thead>
                <tbody>
                  {marks.map(({ position, price, quoteStatus, pnl, valuation }) => {
                    const selected = selectedId === positionIdentity(position);
                    return (
                      <tr
                        key={positionIdentity(position)}
                        onClick={() => selectPosition(position)}
                        data-selected={selected}>
                        <th scope="row">
                          <button
                            type="button"
                            aria-pressed={selected}>
                            <div>
                              {position.symbol}{" "}
                              <SideBadge
                                side={position.position_side ?? position.direction} />
                            </div>
                            <div>
                              {position.currency} ·{" "}
                              {formatNumber(Math.abs(position.quantity), 8)} units
                            </div>
                          </button>
                        </th>
                        <td>
                          {formatMoney(position.average_entry_price ?? position.average_cost, position.currency, 6)}
                        </td>
                        <td>
                          <div>
                            {price == null
                              ? "Unavailable"
                              : formatMoney(price, position.currency, 6)}
                          </div>
                          <span>{quoteStatus}</span>
                        </td>
                        <td>{formatMoney(valuation?.marketValue ?? null, position.currency)}</td>
                        <td data-tone={pnl ? (pnl > 0 ? 'positive' : 'negative') : undefined}>
                          <div>
                            {pnl == null
                              ? "Unavailable"
                              : formatMoney(pnl, position.currency)}{" "}
                            <span>
                              (
                              {formatPercent(
                                pnl === null || !position.cost_basis
                                  ? null
                                  : (pnl * 100) / position.cost_basis,
                                2,
                                true,
                              )}
                              )
                            </span>
                          </div>
                        </td>
                        <td>
                          <Button
                            onClick={(event) => { event.stopPropagation(); startClosePosition(position); }}>
                            <CircleX aria-hidden="true" />Close
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <div>
              No open positions. Use the Long/Short entry panel below to begin
              tracking exposure.
            </div>
          )}
        </div>
      </section>
      <div className="position-editor">
        <aside>
          <div><h2><Plus aria-hidden="true" />Open Position</h2></div>
          <TransactionForm
            recoveryPending={Boolean(pendingKey)}
            positions={positionRows}
            onRecorded={handleRecorded} />
        </aside>
        <section>
          <div><h2><PanelRightOpen aria-hidden="true" />Position details</h2></div>
          <div>
            <PositionDetailPanel
              detail={detail.data}
              loading={detail.loading}
              refreshing={detail.refreshing}
              error={detail.error}
              mark={marks.find(({ position }) => positionIdentity(position) === selectedId)}
              onReload={() => {
                detail.reload();
                refreshQuotes();
              }}
              onClose={() => {
                setDetailsHidden(true);
                setSelectedId(null);
              }}
              onClosePosition={startClosePosition} />
          </div>
        </section>
      </div>
      <section>
        <div>
          <h2><History aria-hidden="true" />All transactions</h2>
          <div>
            <span>
              {transactions.data?.transactions.length ?? 0} ledger rows
            </span>
          </div>
        </div>
        <div>
          {transactions.error && transactions.data ? <Notice tone="warning">Showing the last available history. {transactions.error}</Notice> : null}
          {transactions.loading && !transactions.data ? (
            <LoadingPanel label="Loading history" />
          ) : transactions.error && !transactions.data ? (
            <ErrorState
              message={transactions.error}
              onRetry={transactions.reload} />
          ) : (
            <TransactionsTable
              transactions={transactions.data?.transactions ?? []}
              onDelete={(transaction) => {
                setError(null);
                setPendingDelete(transaction);
                setDeleteOpen(true);
              }}
              deleting={deleting} />
          )}
        </div>
      </section>
      {pendingDelete ? <Dialog open={deleteOpen} title="Delete transaction?" onClose={() => setDeleteOpen(false)} busy={deleting !== null}>
        <p>Delete the {intentLabel(pendingDelete)} for {pendingDelete.symbol}? The ledger will be revalidated.</p>
        {error ? <p role="alert">{error}</p> : null}
        <div>
          <Button autoFocus onClick={() => setDeleteOpen(false)} disabled={deleting !== null}>Cancel</Button>
          <Button destructive loading={deleting !== null} onClick={() => void deleteTransaction(pendingDelete)}><Trash2 aria-hidden="true" />Delete transaction</Button>
        </div>
      </Dialog> : null}
      <ClosePositionDialog
        open={closeOpen}
        recoveryPending={Boolean(pendingKey)}
        position={closePosition}
        onClose={() => setCloseOpen(false)}
        onRecorded={handleRecorded} />
    </div>
  );
}
