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
  toneForNumber,
} from "../utils/format";
import { directionLabel, directionOf, positionActivity, positionIdentity, positionLabels } from "../utils/positionTerminology";
import { isLiveValuationQuote, quoteStatus } from "../utils/quoteQuality";
import { latestValuation } from "../utils/portfolioValuation";
import { ClosePositionDialog } from "../components/portfolio/ClosePositionDialog";
import "../styles/workspaces.css";

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Request failed";
}
function intentLabel(transaction: Transaction): string {
  const { action, direction } = positionActivity(transaction);
  return `${action} ${directionLabel(direction)}`;
}
function pnlTone(value: number | null | undefined) {
  const current = toneForNumber(value);
  return current === "neutral" ? "muted" : current;
}
const pnlColor = {
  positive: "text-terminal-green",
  negative: "text-terminal-red",
  muted: "text-terminal-muted",
};
function SideBadge({ side }: { side: Position["position_side"] }) {
  return (
    <Badge tone={side === "SHORT" ? "negative" : side === "LONG" ? "positive" : "neutral"}>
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
    <div className="app-page workstation-page portfolio-workspace">
      <div className="portfolio-page-header"><PageHeader title="Portfolio" actions={<>
          <span
            className={
              !marks.length ? "text-terminal-muted" : connected ? "text-terminal-green" : "text-terminal-amber"
            }
          >
            {positions.refreshing || transactions.refreshing ? "Updating ledger…" : !summary ? "Awaiting ledger" : !marks.length ? "No open positions" : connected ? "Live" : "Partial / Unavailable"}
          </span>
          <Button size="sm" icon="refresh" onClick={reloadPortfolio} loading={positions.refreshing || transactions.refreshing}>
            Refresh
          </Button>
      </>} /></div>
      {message ? (
        <Notice tone="positive" className="mb-3">
          {message}
        </Notice>
      ) : null}
      {error && !pendingDelete ? (
        <Notice tone="negative" className="mb-3">
          {error}
        </Notice>
      ) : null}
      {pendingKey ? (
        <Notice tone="warning" className="mb-3">
          <p>{submitting ? "Recording transaction…" : checkingSubmission ? "Checking transaction status…" : recoveryMessage ?? "A transaction is awaiting confirmation."}</p>
          {!submitting ? (
            <div className="mt-2 flex flex-wrap gap-2">
              <Button size="sm" disabled={checkingSubmission} onClick={() => void recoverSubmission(pendingKey)}>Check status</Button>
              <Button size="sm" disabled={checkingSubmission} onClick={() => void recoverSubmission(pendingKey, true)}>Cancel pending submission</Button>
            </div>
          ) : null}
        </Notice>
      ) : recoveryMessage ? <Notice className="mb-3">{recoveryMessage}</Notice> : null}
      <section
        aria-label="Portfolio performance"
        className="workstation-metrics workstation-metrics--markets mb-3"
      >
        <div className="workstation-metric-group workstation-metric-group--three workstation-metric-group--highlighted">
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
                surface={false}
                label={label}
                value={formatPercent(pct, 2, true)}
                tone={pnlTone(pct)}
                hint={`Total P&L · ${formatMoney(net, currency)}`}
                tabIndex={0}
                data-tooltip="Total P&L as a percentage of lifetime gross entry notional"
              />
            );
          })}
        </div>
        <div className="workstation-metric-group">
          <Stat
            surface={false}
            label="Total Trades Taken"
            value={summary?.total_trades_taken?.toLocaleString() ?? "—"}
            hint="All markets · lifetime"
          />
          <Stat
            surface={false}
            label="Combined Profit Factor"
            value={infinite ? "∞" : (factor?.toFixed(2) ?? "—")}
            tone={infinite ? "positive" : factor === 1 ? "neutral" : pnlTone(factor == null ? null : factor - 1)}
            hint={
              summary?.profit_factor_status === "incomplete"
                ? "Incomplete · eligible returns only"
                : "Closed trade returns"
            }
            tabIndex={0}
            data-tooltip="Winning percentage returns divided by absolute losing percentage returns across all markets, without currency conversion"
          />
        </div>
      </section>
      <section className="portfolio-panel mb-3">
        <div className="portfolio-panel-head">
          <h2>{positionLabels.positions}</h2>
          <div className="flex items-center gap-2">
          <span className="text-xs text-terminal-muted">
            {positionRows.length} positions
          </span>
          </div>
        </div>
        <div>
        {positions.error && snapshot ? <Notice tone="warning" className="mb-2">Showing the last available positions. {positions.error}</Notice> : null}
        {positions.loading && !snapshot ? (
          <LoadingPanel label="Loading positions" rows={4} />
        ) : positions.error && !snapshot ? (
          <ErrorState message={positions.error} onRetry={positions.reload} />
        ) : positionRows.length ? (
          <div className="workstation-table-scroll portfolio-table-scroll" role="region" aria-label="Open positions table" tabIndex={0}>
            <table className="workstation-table portfolio-table text-xs">
              <colgroup>
                <col className="w-[19%]" />
                <col className="w-[17%]" />
                <col className="w-[17%]" />
                <col className="w-[17%]" />
                <col />
                <col className="w-[5.25rem]" />
              </colgroup>
              <thead><tr>
                <th scope="col" className="text-left font-medium">Instrument</th>
                <th scope="col" className="text-right font-medium">{positionLabels.averageEntry}</th>
                <th scope="col" className="text-right font-medium">{positionLabels.marketPrice}</th>
                <th scope="col" className="text-right font-medium">{positionLabels.currentNotional}</th>
                <th scope="col" className="text-right font-medium">{positionLabels.unrealized}</th>
                <th scope="col"><span className="sr-only">Position actions</span></th>
              </tr></thead>
              <tbody>
            {marks.map(({ position, price, live, quoteStatus, pnl, valuation }) => {
              const selected = selectedId === positionIdentity(position);
              return (
                <tr
                  key={positionIdentity(position)}
                  onClick={() => selectPosition(position)}
                  data-selected={selected}
                  className="cursor-pointer"
                >
                  <th scope="row" className="text-left font-normal">
                  <button
                    type="button"
                    className="w-full text-left"
                    aria-pressed={selected}
                  >
                    <div className="flex items-center gap-2 font-semibold">
                      {position.symbol}{" "}
                      <SideBadge
                        side={position.position_side ?? position.direction}
                      />
                    </div>
                    <div className="mt-1 text-2xs text-terminal-muted">
                      {position.currency} ·{" "}
                      {formatNumber(Math.abs(position.quantity), 8)} units
                    </div>
                  </button>
                  </th>
                  <td className="num text-right">
                      {formatMoney(position.average_entry_price ?? position.average_cost, position.currency, 6)}
                  </td>
                  <td className="text-right">
                    <div className="num">
                      {price == null
                        ? "Unavailable"
                        : formatMoney(price, position.currency, 6)}
                    </div>
                    <span className={live ? 'text-2xs text-terminal-muted' : 'text-2xs text-terminal-amber'}>{quoteStatus}</span>
                  </td>
                  <td className="num text-right">{formatMoney(valuation?.marketValue ?? null, position.currency)}</td>
                  <td className="text-right">
                    <div className={`num font-semibold ${pnlColor[pnlTone(pnl)]}`}>
                      {pnl == null
                        ? "Unavailable"
                        : formatMoney(pnl, position.currency)}{" "}
                      <span className="text-2xs">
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
                  <td className="text-right">
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={(event) => { event.stopPropagation(); startClosePosition(position); }}
                  >
                    Close
                  </Button>
                  </td>
                </tr>
              );
            })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="py-8 text-center text-sm text-terminal-muted">
            No open positions. Use the Long/Short entry panel below to begin
            tracking exposure.
          </div>
        )}
        </div>
      </section>
      <div className="grid gap-3 xl:grid-cols-12">
        <aside className="portfolio-panel portfolio-entry-panel xl:col-span-5">
          <div className="portfolio-panel-head"><h2>Open Position</h2></div>
          <TransactionForm
            recoveryPending={Boolean(pendingKey)}
            positions={positionRows}
            onRecorded={handleRecorded}
          />
        </aside>
        <section className="portfolio-panel portfolio-detail-panel xl:col-span-7">
          <div className="portfolio-panel-head"><h2>Position details</h2></div>
          <div className="portfolio-detail-state">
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
            onClosePosition={startClosePosition}
          />
          </div>
        </section>
      </div>
      <section className="portfolio-panel mt-3">
        <div className="portfolio-panel-head">
          <h2>Position history</h2>
          <div className="flex items-center gap-2">
          <span className="text-xs text-terminal-muted">
            {transactions.data?.transactions.length ?? 0} ledger rows
          </span>
          </div>
        </div>
        <div>
        {transactions.error && transactions.data ? <Notice tone="warning" className="mb-2">Showing the last available history. {transactions.error}</Notice> : null}
        {transactions.loading && !transactions.data ? (
          <LoadingPanel label="Loading history" rows={4} />
        ) : transactions.error && !transactions.data ? (
          <ErrorState
            message={transactions.error}
            onRetry={transactions.reload}
          />
        ) : (
          <TransactionsTable
            transactions={transactions.data?.transactions ?? []}
            onDelete={(transaction) => {
              setError(null);
              setPendingDelete(transaction);
              setDeleteOpen(true);
            }}
            deleting={deleting}
          />
        )}
        </div>
      </section>
      {pendingDelete ? <Dialog className="portfolio-dialog" open={deleteOpen} title="Delete transaction?" onClose={() => setDeleteOpen(false)} busy={deleting !== null}>
        <p className="text-xs leading-relaxed text-terminal-muted">Delete the {intentLabel(pendingDelete)} for {pendingDelete.symbol}? The ledger will be revalidated.</p>
        {error ? <p role="alert" className="mt-2 text-xs text-terminal-red">{error}</p> : null}
        <div className="mt-4 flex justify-end gap-2">
          <Button autoFocus onClick={() => setDeleteOpen(false)} disabled={deleting !== null}>Cancel</Button>
          <Button variant="danger" loading={deleting !== null} onClick={() => void deleteTransaction(pendingDelete)}>Delete transaction</Button>
        </div>
      </Dialog> : null}
      <ClosePositionDialog
        open={closeOpen}
        recoveryPending={Boolean(pendingKey)}
        position={closePosition}
        onClose={() => setCloseOpen(false)}
        onRecorded={handleRecorded}
      />
    </div>
  );
}
