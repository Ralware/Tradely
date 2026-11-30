# Market data quality

The quote service records instrument identity, provider, exchange, currency, observation time, retrieval time, and market status. Cached quotes are reassessed when presented. Provider observations can be live, delayed, end-of-day, cached, stale, historical, or unavailable.

The backend uses one validation rule for live valuation and transaction references. It checks identity, currency, an eligible session, tradability, verified no-delay metadata, finite positive price and observation timestamp. Live valuation expires at 60 seconds. Transaction references expire at the configured `PORTFOLIO_EXECUTION_MAX_QUOTE_AGE_SECONDS`, which defaults to 30 and is capped at 60. The expiry instant is ineligible. Observations up to five seconds ahead of the backend clock are tolerated. The browser consumes the backend eligibility and expiration fields. Active symbols get persistent TradingView observations where available. [Portfolio delivery and entitlement details](PORTFOLIO_HEDGE_MODE.md)

In-memory quote, failure and trading-rule caches each retain at most 1,024 identities. The SQLite snapshot write checks time inside the write transaction to prevent an older price from replacing a newer persisted observation.

The bridge bounds waiting requests and rejects excess work with a structured `503`. It reserves concurrency for quote requests and publishes active and waiting counts in its health response. Disconnected direct quote and cache-bypassing history requests leave the wait queue. A rejected or timed-out request still follows the quote service's existing fallback rules. Transaction recovery looks up the ledger directly.
