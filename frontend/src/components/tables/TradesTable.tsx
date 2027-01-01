import { ChevronLeft, ChevronRight } from 'lucide-react';
import { useState } from "react";
import { Button } from "../common/Button";
import type { BacktestTrade } from "../../types/api";
import {
  formatDateTime,
  formatNumber,
} from "../../utils/format";
import { EmptyState } from "../common/States";

import { display as amount, percent, pnl, tone } from '../backtesting/performance';
import { Columns } from '../backtesting/PerformancePlots';

const PAGE_SIZE = 100;

export function TradesTable({ trades, offset = 0, currency, pricePrecision = 2, utc = false, onSelect }: {
  trades: BacktestTrade[]; offset?: number; currency?: string | null; pricePrecision?: number; utc?: boolean; onSelect?: (trade: BacktestTrade) => void;
}) {
  const [selection, setSelection] = useState({ trades, page: 0 });
  const page = selection.trades === trades ? selection.page : 0;
  const start = page * PAGE_SIZE;
  const end = Math.min(start + PAGE_SIZE, trades.length);
  const visible = trades.slice(start, end);
  const timestamp = (value: string | null | undefined) => utc && value
    ? new Date(value).toISOString().slice(0, 19).replace('T', ' ')
    : formatDateTime(value);
  const display = (value: number, precision: number) => value !== 0 && Math.abs(value) < 0.5 * 10 ** -precision
    ? value.toExponential(4) : formatNumber(value, precision);
  if (trades.length === 0) {
    return (
      <EmptyState
        title="No Completed Trades"
        description="The strategy produced no round trips." />
    );
  }

  return (
    <>
      {trades.length > PAGE_SIZE && (
        <nav aria-label="Trade history pages">
          <span role="status">
            {start + 1}–{end} of {trades.length}
          </span>
          <Button disabled={!page} onClick={() => setSelection({ trades, page: page - 1 })}><ChevronLeft aria-hidden="true" />Previous</Button>
          <Button disabled={end === trades.length} onClick={() => setSelection({ trades, page: page + 1 })}><ChevronRight aria-hidden="true" />Next</Button>
        </nav>
      )}
      <Columns rows={visible.map((trade, i) => ({
        label: '#' + (offset + start + i + 1), value: trade.net_pnl,
      }))} label={'Net P&L by row (' + (currency ?? 'native currency') + ') · n = ' + visible.length} format={pnl} />
      <small>Row numbers follow the current sort and filters. {utc && 'Times in UTC.'}</small>
      <div className="bt-ledger" role="region" aria-label="Backtest trades table" tabIndex={0}>
        <table>
          <thead>
            <tr>
              <th scope="col">#</th>
              <th scope="col">Direction</th>
              <th scope="col">Entry</th>
              <th scope="col">Exit</th>
              <th scope="col">Entry Price</th>
              <th scope="col">Exit Price</th>
              <th scope="col">Quantity</th>
              <th scope="col">Held (h)</th>
              <th scope="col">Gross P&amp;L</th>
              <th scope="col">Costs</th>
              <th scope="col">Net P&amp;L</th>
              <th scope="col">Return</th>
              <th scope="col">Net R</th>
              <th scope="col">Reason</th>
              <th scope="col">Signal close</th>
              <th scope="col">Risk budget</th>
              <th scope="col">Initial risk</th>
              <th scope="col">Risk used</th>
              <th scope="col">Gap loss</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((trade, index) => {
              return (
                <tr key={`${trade.entry_time}-${index}`}>
                  <td>{offset + start + index + 1}</td>
                  <td>
                    {trade.direction === "SHORT" ? "Short" : "Long"}
                  </td>
                  <td>
                    {onSelect ? <button type="button" onClick={() => onSelect(trade)}>
                      {timestamp(trade.entry_time)}
                    </button> : timestamp(trade.entry_time)}
                  </td>
                  <td>
                    {trade.exit_time ? timestamp(trade.exit_time)
                      : trade.exit_earliest && trade.exit_latest
                        ? `Intrabar · ${timestamp(trade.exit_earliest)} – ${timestamp(trade.exit_latest)}`
                        : 'Unknown'}
                  </td>
                  <td>
                    {display(trade.entry_price, pricePrecision)}
                  </td>
                  <td>
                    {display(trade.exit_price, pricePrecision)}
                  </td>
                  <td>
                    {display(
                      trade.quantity,
                      Number.isInteger(trade.quantity) ? 0 : 8,
                    )}
                  </td>
                  <td>{amount(trade.holding_hours)}</td>
                  <td data-tone={tone(trade.gross_pnl)}>{pnl(trade.gross_pnl)}</td>
                  <td>{amount(trade.total_costs)}</td>
                  <td data-tone={tone(trade.net_pnl)}>{pnl(trade.net_pnl)}</td>
                  <td data-tone={tone(trade.net_return_pct)}>{percent(trade.net_return_pct)}</td>
                  <td data-tone={tone(trade.r_multiple)}>{amount(trade.r_multiple, 'R', true)}</td>
                  <td>{trade.exit_reason.replaceAll('_', ' ')}</td>
                  <td>{timestamp(trade.signal_close ?? trade.signal_time)}</td>
                  <td>
                    {amount(trade.intended_risk)}
                  </td>
                  <td>{amount(trade.initial_risk)}</td>
                  <td>{trade.risk_utilization == null ? '-' : amount(100 * trade.risk_utilization) + '%'}</td>
                  <td>{amount(trade.gap_excess_loss)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
