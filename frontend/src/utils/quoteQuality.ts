import type { Quote } from "../types/api";

/** Apply the validity window issued by the backend. */
export function isLiveValuationQuote(quote: Quote, now = Date.now()): boolean {
  return quote.valuation_eligible === true && Date.parse(quote.valuation_expires_at ?? '') > now;
}

export function isTransactionQuote(quote: Quote | null, currency: string): quote is Quote {
  return Boolean(quote && quote.currency?.toUpperCase() === currency.toUpperCase()
    && quote.transaction_eligible && Date.parse(quote.transaction_expires_at ?? '') > Date.now());
}

export function quoteStatus(quote: Quote | null | undefined, eligible: boolean): string {
  if (eligible) return quote?.freshness === 'delayed' ? 'Delayed' : 'Live';
  if (quote?.market_status === 'closed') return 'Market Closed';
  if (quote?.freshness === 'delayed' || quote?.freshness === 'eod') return 'Delayed';
  if (quote?.price != null) return 'Stale';
  return 'Unavailable';
}
