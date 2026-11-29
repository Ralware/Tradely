# Market data quality

The quote service records instrument identity, provider, exchange, currency, observation time, retrieval time, and market status. Cached quotes are reassessed when presented. Provider observations can be live, delayed, end-of-day, cached, stale, historical, or unavailable.

Transaction authorization checks instrument and provider identity, currency, session, verified delay, price, and observation age. Set `PORTFOLIO_EXECUTION_MAX_QUOTE_AGE_SECONDS` to control the backend age limit. Portfolio views use backend-provided eligibility and expiration fields. Active symbols get persistent TradingView last-price observations where available. See the [portfolio report](PORTFOLIO_HEDGE_MODE.md) for measured delivery and entitlement limits.

The bridge bounds waiting requests and rejects excess work with a structured `503`. A rejected or timed-out request still follows the quote service's existing fallback rules. Provider data may remain unavailable. Transaction recovery looks up the ledger directly and does not require any market data.
