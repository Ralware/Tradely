import type { Quote } from "../types/api";

/** True only when the provider explicitly verifies a live stream or exchange timestamp. */
export function hasVerifiedNoDelay(quote: Quote): boolean {
  if (quote.delay_seconds != null)
    return quote.delay_seconds === 0 && quote.delay_status !== "unknown";

  if (
    quote.delay_status === "streaming" &&
    quote.update_mode?.toLowerCase() === "streaming"
  )
    return true;

  return (
    quote.delay_status === "exchange_timestamp" &&
    quote.update_mode === "rest_trade_snapshot" &&
    quote.provider === "Binance public Spot REST" &&
    quote.provider_exchange?.toUpperCase() === "BINANCE" &&
    quote.observation_timestamp_source === "Binance aggTrade.T"
  );
}
