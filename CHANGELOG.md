# Changelog

## Unreleased

- Allow independent Long and Short positions on the same instrument and route closes by direction and lifecycle.
- Stream eligible Portfolio observations through a shared TradingView WebSocket and value rows, detail, and summary from the shared price.

- Recover an interrupted Portfolio submission directly from the SQLite ledger. Cancel an unresolved submission atomically before starting another.
- Use exchange session-close equity for intraday equity risk ratios and UTC day-close equity for intraday crypto ratios. Fetch separate warm-up history for bounded backtests.
- Generate fallback price ticks from decimal notation to get consistent values across JavaScript runtimes.
- Limit TradingView bridge queue depth and wait time, return structured overload errors, and spread transient retries with jitter.
- Run independent CI checks after earlier failures, add Windows backend coverage, and run browser journeys and bridge tests in separate jobs.
- Install launcher-managed Node dependencies from the checked-in lockfiles.
- Remove 11 generated backup fixtures from the Git index and extend the database and artifact guards.
