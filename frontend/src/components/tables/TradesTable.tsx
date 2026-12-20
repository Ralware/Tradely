import type { BacktestTrade } from "../../types/api";
import {
  cn,
  formatDateTime,
  formatNumber,
  toneForNumber,
} from "../../utils/format";
import { EmptyState } from "../common/States";

export function TradesTable({ trades }: { trades: BacktestTrade[] }) {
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
            <th scope="col">Risk budget</th>
            <th scope="col">Initial risk</th>
            <th scope="col">Risk used</th>
            <th scope="col">Net R</th>
            <th scope="col">Gap loss</th>
            <th scope="col">Reason</th>
          </tr>
        </thead>
        <tbody>
          {trades.map((trade, index) => {
            const tone = toneForNumber(trade.net_pnl);
            return (
              <tr key={`${trade.entry_time}-${index}`}>
                <td className="num text-terminal-muted">
                  {formatDateTime(trade.signal_close ?? trade.signal_time)}
                </td>
                <td className="text-terminal-text">
                  {trade.direction === "SHORT" ? "Short" : "Long"}
                </td>
                <td className="num text-terminal-muted">
                  {formatDateTime(trade.entry_time)}
                </td>
                <td className="num text-terminal-muted">
                  {trade.exit_time ? formatDateTime(trade.exit_time)
                    : trade.exit_earliest && trade.exit_latest
                      ? `Intrabar · ${formatDateTime(trade.exit_earliest)} – ${formatDateTime(trade.exit_latest)}`
                      : 'Unknown'}
                </td>
                <td className="num text-right text-terminal-text">
                  {formatNumber(trade.entry_price, 2)}
                </td>
                <td className="num text-right text-terminal-text">
                  {formatNumber(trade.exit_price, 2)}
                </td>
                <td className="num text-right text-terminal-muted">
                  {formatNumber(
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
                <td className="text-terminal-muted">
                  {formatNumber(trade.intended_risk, 2)}
                </td>
                <td className="num">{formatNumber(trade.initial_risk, 2)}</td>
                <td className="num">{trade.risk_utilization == null ? '-' : formatNumber(100 * trade.risk_utilization, 1) + '%'}</td>
                <td className="num">{formatNumber(trade.r_multiple, 2)}</td>
                <td className="num">{formatNumber(trade.gap_excess_loss, 2)}</td>
                <td className="text-terminal-muted">
                  {trade.exit_reason}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
