import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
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
import { Button } from "../components/common/Button";
import { Card } from "../components/common/Card";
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
import { valuePositionAtPrice } from "../utils/portfolioValuation";
import { ClosePositionDialog } from "../components/portfolio/ClosePositionDialog";

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Request failed";
}
function intentLabel(transaction: Transaction): string {
  const { action, direction } = positionActivity(transaction);
  return `${action} ${directionLabel(direction)}`;
}
function tone(value: number | null | undefined): string {
  const current = toneForNumber(value);
  return current === "positive"
    ? "text-terminal-green"
    : current === "negative"
      ? "text-terminal-red"
      : "text-terminal-muted";
}
function Metric({
  label,
  value,
  subtitle,
  title,
  className = "",
}: {
  label: string;
  value: string;
  subtitle: string;
  title?: string;
  className?: string;
}) {
  return (
    <div
      tabIndex={0} data-tooltip={title}
      className="rounded-lg border border-terminal-border bg-terminal-surface px-4 py-3"
    >
      <div className="text-xs text-terminal-muted">{label}</div>
      <div
        className={`num mt-1 text-xl font-semibold tabular-nums ${className}`}
      >
        {value}
      </div>
      <div className="text-xs text-terminal-muted">{subtitle}</div>
    </div>
  );
}
function SideBadge({ side }: { side: Position["position_side"] }) {
  return (
    <span
      className={
        side === "SHORT"
          ? "rounded bg-terminal-selected px-2 py-1 text-2xs font-semibold text-terminal-red"
          : "rounded bg-terminal-selected px-2 py-1 text-2xs font-semibold text-terminal-green"
      }
    >
      {side ? directionLabel(side) : "Unavailable"}
    </span>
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
  const positionRows = snapshot?.positions ?? [];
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
  const [deleting, setDeleting] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [closePosition, setClosePosition] = useState<Position | null>(null);
  const pendingKey = useSyncExternalStore(subscribePendingTransaction, pendingTransactionKey);
  const submitting = useSyncExternalStore(subscribePendingTransaction, transactionSubmitting);
  const [checkingSubmission, setCheckingSubmission] = useState(false);
  const [recoveryMessage, setRecoveryMessage] = useState<string | null>(null);
  const [valuationClock, setValuationClock] = useState(Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setValuationClock(Date.now()), 1_000);
    return () => window.clearInterval(timer);
  }, []);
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
  useEffect(() => {
    if (pendingKey && !submitting) void recoverSubmission(pendingKey);
  }, [pendingKey, submitting]);
  function handleRecorded(saved: AddTransactionResponse, savedMessage: string) {
    setError(null);
    setMessage(savedMessage);
    setRecorded({ positions: saved.positions, summary: saved.summary });
    setClosePosition(null);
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
      setPendingDelete(null);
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
  }

  const summary = snapshot?.summary;
  const marks = positionRows.map((position) => {
    const quote = quotes.get(position.instrument_id) ?? position.quote;
    const price = quote &&
      quote.instrument_id === position.instrument_id &&
      quote.currency === position.currency &&
      quote.price !== null && Number.isFinite(quote.price) && quote.price > 0
      ? quote.price
      : null;
    const live = Boolean(quote && price !== null && isLiveValuationQuote(quote, valuationClock));
    const status = quoteStatus(quote, live);
    const valuation = live && price !== null
      ? valuePositionAtPrice(position, price, quote?.price_decimal)
      : null;
    const pnl = valuation?.unrealizedPnl ?? null;
    return { position, price, live, quoteStatus: status, pnl, valuation };
  });
  const connected =
    Boolean(summary) && marks.every((mark) => mark.live);
  const factor = summary?.combined_profit_factor;
  const infinite = summary?.profit_factor_result === "infinite";

  return (
    <div className="app-page">
      <div className="mb-4 flex items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight">Portfolio</h1>

        </div>
        <div className="flex items-center gap-3 text-xs">
          <span
            className={
              connected ? "text-terminal-green" : "text-terminal-amber"
            }
          >
            {connected ? "Live" : "Partial / Unavailable"}
          </span>
          <Button size="sm" icon="refresh" onClick={reloadPortfolio}>
            Refresh
          </Button>
        </div>
      </div>
      {message ? (
        <Notice tone="positive" className="mb-3">
          {message}
        </Notice>
      ) : null}
      {error ? (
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
        className="mb-3 grid gap-2 sm:grid-cols-2 xl:grid-cols-5"
      >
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
            <Metric
              key={currency}
              label={label}
              value={formatPercent(pct, 2, true)}
              className={tone(pct)}
              subtitle={`Total P&L · ${formatMoney(net, currency)}`}
              title="Total P&L as a percentage of lifetime gross entry notional"
            />
          );
        })}
        <Metric
          label="Total Trades Taken"
          value={summary?.total_trades_taken?.toLocaleString() ?? "—"}
          subtitle="All markets · lifetime"
        />
        <Metric
          label="Combined Profit Factor"
          value={infinite ? "∞" : (factor?.toFixed(2) ?? "—")}
          className={
            infinite
              ? "text-terminal-green"
              : factor === 1
                ? "text-terminal-text"
                : tone(factor == null ? null : factor - 1)
          }
          subtitle={
            summary?.profit_factor_status === "incomplete"
              ? "Incomplete · eligible returns only"
              : "Closed trade returns"
          }
          title="Winning percentage returns divided by absolute losing percentage returns across all markets, without currency conversion"
        />
      </section>
      <Card
        className="mb-3"
        title={positionLabels.positions}
        actions={
          <span className="text-xs text-terminal-muted">
            {positionRows.length} positions
          </span>
        }
      >
        {positions.loading && !positions.data ? (
          <LoadingPanel label="Loading positions" rows={4} />
        ) : positions.error ? (
          <ErrorState message={positions.error} onRetry={positions.reload} />
        ) : positionRows.length ? (
          <div className="space-y-1">
            {marks.map(({ position, price, live, quoteStatus, pnl, valuation }) => {
              return (
                <div
                  key={positionIdentity(position)}
                  onClick={() => selectPosition(position)}
                  className="grid gap-3 border-b border-terminal-borderSoft py-3 last:border-0 md:grid-cols-[1.4fr_1fr_1fr_1fr_1fr_auto] md:items-center"
                >
                  <button
                    type="button"
                    className="text-left"
                    aria-pressed={selectedId === positionIdentity(position)}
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
                  <div>
                    <div className="text-2xs text-terminal-muted">
                      {positionLabels.averageEntry}
                    </div>
                    <div className="num">
                      {formatMoney(position.average_entry_price ?? position.average_cost, position.currency, 6)}
                    </div>
                  </div>
                  <div>
                    <div className="flex items-center gap-2 text-2xs text-terminal-muted">
                      {positionLabels.marketPrice}
                      {price !== null && !live ? (
                        <span className="rounded border border-terminal-border px-1.5 py-0.5 text-terminal-amber">
                          {quoteStatus}
                        </span>
                      ) : null}
                    </div>
                    <div className="num">
                      {price == null
                        ? "Unavailable"
                        : formatMoney(price, position.currency, 6)}
                    </div>
                  </div>
                  <div>
                    <div className="text-2xs text-terminal-muted">{positionLabels.currentNotional}</div>
                    <div className="num">{formatMoney(valuation?.marketValue ?? null, position.currency)}</div>
                  </div>
                  <div>
                    <div className="text-2xs text-terminal-muted">
                      {positionLabels.unrealized}
                    </div>
                    <div className={`num font-semibold ${tone(pnl)}`}>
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
                    {pnl !== null && !live ? (
                      <div className="mt-0.5 text-2xs text-terminal-muted">
                        Calculated from {quoteStatus.toLowerCase()} quote
                      </div>
                    ) : null}
                  </div>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={(event) => { event.stopPropagation(); startClosePosition(position); }}
                  >
                    Close
                  </Button>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="py-8 text-center text-sm text-terminal-muted">
            No open positions. Use the Long/Short entry panel below to begin
            tracking exposure.
          </div>
        )}
      </Card>
      <div className="grid gap-3 xl:grid-cols-12">
        <div className="xl:col-span-5">
          <TransactionForm
            recoveryPending={Boolean(pendingKey)}
            positions={positionRows}
            onRecorded={handleRecorded}
          />
        </div>
        <Card className="xl:col-span-7" title="Position details">
          <PositionDetailPanel
            detail={detail.data}
            loading={detail.loading}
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
        </Card>
      </div>
      <Card
        className="mt-3"
        title="Position history"
        actions={
          <span className="text-xs text-terminal-muted">
            {transactions.data?.transactions.length ?? 0} ledger rows
          </span>
        }
      >
        {transactions.loading && !transactions.data ? (
          <LoadingPanel label="Loading history" rows={4} />
        ) : transactions.error ? (
          <ErrorState
            message={transactions.error}
            onRetry={transactions.reload}
          />
        ) : (
          <TransactionsTable
            transactions={transactions.data?.transactions ?? []}
            onDelete={setPendingDelete}
            deleting={deleting}
          />
        )}
      </Card>
      {pendingDelete ? <Dialog title="Delete transaction?" onClose={() => setPendingDelete(null)} busy={deleting !== null}>
        <p className="text-xs leading-relaxed text-terminal-muted">Delete the {intentLabel(pendingDelete)} for {pendingDelete.symbol}? The ledger will be revalidated.</p>
        {error ? <p role="alert" className="mt-2 text-xs text-terminal-red">{error}</p> : null}
        <div className="mt-4 flex justify-end gap-2">
          <Button autoFocus onClick={() => setPendingDelete(null)} disabled={deleting !== null}>Cancel</Button>
          <Button variant="danger" loading={deleting !== null} onClick={() => void deleteTransaction(pendingDelete)}>Delete transaction</Button>
        </div>
      </Dialog> : null}
      <ClosePositionDialog
        recoveryPending={Boolean(pendingKey)}
        position={closePosition}
        onClose={() => setClosePosition(null)}
        onRecorded={handleRecorded}
      />
    </div>
  );
}
