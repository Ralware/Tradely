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

/** A quote suitable for live portfolio valuation, using the backend's 30s policy. */
export function isLiveValuationQuote(quote: Quote, now = Date.now()): boolean {
  if (quote.valuation_eligible !== undefined) {
    return quote.valuation_eligible && Date.parse(quote.valuation_expires_at ?? '') > now;
  }
  const observedAt = quote.quote_time ? Date.parse(quote.quote_time) : Number.NaN;
  const age = now - observedAt;
  return Number.isFinite(observedAt)
    && age >= -5_000
    && age <= 30_000
    && quote.price !== null
    && Number.isFinite(quote.price)
    && quote.price > 0
    && quote.freshness === 'live'
    && quote.quote_type === 'real_time'
    && quote.is_stale === false
    && quote.is_tradable !== false
    && hasVerifiedNoDelay(quote);
}

export function isTransactionQuote(quote: Quote | null, currency: string): quote is Quote {
  return Boolean(quote && quote.currency?.toUpperCase() === currency.toUpperCase()
    && quote.transaction_eligible && Date.parse(quote.transaction_expires_at ?? '') > Date.now());
}

export function quoteStatus(quote: Quote | null | undefined, eligible: boolean): string {
  if (eligible) return 'Live';
  if (quote?.market_status === 'closed') return 'Market Closed';
  if (quote?.freshness === 'delayed' || quote?.freshness === 'eod') return 'Delayed';
  if (quote?.price != null) return 'Stale';
  return 'Unavailable';
}
