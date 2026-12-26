import { useState } from "react";
import { Button } from "../common/Button";
import type { BacktestTrade } from "../../types/api";
import {
  cn,
  formatDateTime,
  formatNumber,
  toneForNumber,
} from "../../utils/format";
import { EmptyState } from "../common/States";

const PAGE_SIZE = 100;

export function TradesTable({ trades, pricePrecision = 2, utc = false, onSelect }: {
  trades: BacktestTrade[]; pricePrecision?: number; utc?: boolean; onSelect?: (trade: BacktestTrade) => void;
}) {
  const [selection, setSelection] = useState({ trades, page: 0 });
  const page = selection.trades === trades ? selection.page : 0;
  const start = page * PAGE_SIZE;
  const end = Math.min(start + PAGE_SIZE, trades.length);
  const timestamp = (value: string | null | undefined) => utc && value
    ? new Date(value).toLocaleString(undefined, { timeZone: 'UTC', timeZoneName: 'short' })
    : formatDateTime(value);
  const display = (value: number, precision: number) => value !== 0 && Math.abs(value) < 0.5 * 10 ** -precision
    ? value.toExponential(4) : formatNumber(value, precision);
  if (trades.length === 0) {
    return (
      <EmptyState
        title="No Completed Trades"
        description="The strategy produced no round trips."
        icon="flask"
      />
    );
  }

  return (
    <>
      {trades.length > PAGE_SIZE && (
        <nav aria-label="Trade history pages" className="mb-2 flex items-center justify-end gap-2">
          <span className="num text-xs text-terminal-muted" role="status">
            {start + 1}–{end} of {trades.length}
          </span>
          <Button disabled={!page} onClick={() => setSelection({ trades, page: page - 1 })}>Previous</Button>
          <Button disabled={end === trades.length} onClick={() => setSelection({ trades, page: page + 1 })}>Next</Button>
        </nav>
      )}
      <div className="workstation-ledger-scroll" role="region" aria-label="Backtest trades table" tabIndex={0}>
        <table className="workstation-table workstation-ledger-table text-left text-xs">
          <thead>
            <tr>
              <th scope="col">Signal close</th>
              <th scope="col">Direction</th>
              <th scope="col">Entry</th>
              <th scope="col">Exit</th>
              <th scope="col" className="text-right">Entry Price</th>
              <th scope="col" className="text-right">Exit Price</th>
              <th scope="col" className="text-right">Quantity</th>
              <th scope="col" className="text-right">Costs</th>
              <th scope="col" className="text-right">Net P&amp;L</th>
              <th scope="col" className="text-right">Risk budget</th>
              <th scope="col" className="text-right">Initial risk</th>
              <th scope="col" className="text-right">Risk used</th>
              <th scope="col" className="text-right">Net R</th>
              <th scope="col" className="text-right">Gap loss</th>
              <th scope="col">Reason</th>
            </tr>
          </thead>
          <tbody>
            {trades.slice(start, end).map((trade, index) => {
              const tone = toneForNumber(trade.net_pnl);
              return (
                <tr key={`${trade.entry_time}-${index}`}>
                  <td className="num text-terminal-muted">
                    {timestamp(trade.signal_close ?? trade.signal_time)}
                  </td>
                  <td className="text-terminal-text">
                    {trade.direction === "SHORT" ? "Short" : "Long"}
                  </td>
                  <td className="num text-terminal-muted">
                    {onSelect ? <button type="button" className="underline" onClick={() => onSelect(trade)}>
                      {timestamp(trade.entry_time)}
                    </button> : timestamp(trade.entry_time)}
                  </td>
                  <td className="num text-terminal-muted">
                    {trade.exit_time ? timestamp(trade.exit_time)
                      : trade.exit_earliest && trade.exit_latest
                        ? `Intrabar · ${timestamp(trade.exit_earliest)} – ${timestamp(trade.exit_latest)}`
                        : 'Unknown'}
                  </td>
                  <td className="num text-right text-terminal-text">
                    {display(trade.entry_price, pricePrecision)}
                  </td>
                  <td className="num text-right text-terminal-text">
                    {display(trade.exit_price, pricePrecision)}
                  </td>
                  <td className="num text-right text-terminal-muted">
                    {display(
                      trade.quantity,
                      Number.isInteger(trade.quantity) ? 0 : 8,
                    )}
                  </td>
                  <td className="num text-right text-terminal-muted">
                    {formatNumber(trade.total_costs, 2)}
                  </td>
                  <td
                    className={cn(
                      "num text-right font-medium",
                      tone === "positive"
                        ? "text-terminal-green"
                        : tone === "negative"
                          ? "text-terminal-red"
                          : "text-terminal-muted",
                    )}
                  >
                    {formatNumber(trade.net_pnl, 2)}
                  </td>
                  <td className="num text-right text-terminal-muted">
                    {formatNumber(trade.intended_risk, 2)}
                  </td>
                  <td className="num text-right">{formatNumber(trade.initial_risk, 2)}</td>
                  <td className="num text-right">{trade.risk_utilization == null ? '-' : formatNumber(100 * trade.risk_utilization, 1) + '%'}</td>
                  <td className="num text-right">{formatNumber(trade.r_multiple, 2)}</td>
                  <td className="num text-right">{formatNumber(trade.gap_excess_loss, 2)}</td>
                  <td className="text-terminal-muted">
                    {trade.exit_reason}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
