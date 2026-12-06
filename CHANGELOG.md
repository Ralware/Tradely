# Changelog

## Unreleased

- Recover damaged Python distribution metadata with a launcher-managed, hashed environment rebuild. Preserve the prior environment and skip installs when both dependency fingerprints validate.
- Track missing historical observations through bounded retries, and reconcile native and derived Yahoo prices after verified splits. Validate browser snapshots against the provider, adjustment policy, session and dataset revision.
- Enclose the daily, weekly and monthly Open Price Comparison cards below the chart in one panel. Show solid movement segments and proportional opening ticks, retain observed extremes and preserve the overlays.
- Keep the chart mounted during timeframe changes and display candle close times in the browser’s local timezone. Show the animated white Market Sync waveform at the bottom of Analytics and use lightweight summary polling.
- Make the Windows startup recovery verifier’s logs safe on legacy-codepage streams.
- Synchronize 1H, 2H, 4H, 1D, 1W and 1M by default. Allow compatible optional intervals on demand and retire obsolete queued watchlist jobs in schema 16 while preserving observations.

- Route crypto to Binance Spot and equities to Yahoo Finance. Remove the bridge from normal startup, shutdown and required CI.
- Persist completed candles and retrieved range metadata in SQLite. Reuse confirmed history for charts, analytics and backtesting.
- Synchronize supported watchlist series in the background. Expose series progress and actual provider request counters.
- Render confirmed and forming bars separately with a local close countdown, regular-session price ranges and optional extrema overlays.
- Use timestamped Binance trades for live valuation. Display Yahoo Finance marks as delayed and support explicitly signed manual-price ledger entries.
- Back up and migrate database schema 13 to 14. Retain previously recorded financial and TradingView provenance.


- Keep local access sign-in-free while validating browser origin, bounding JSON request bodies and limiting API traffic.
- Render indicator dropdowns, RGB pickers, checkboxes and tooltips with Tradely's styles.
- Use one backend quote-expiry rule for live valuation and transaction references, and aggregate native-currency P&L from exact decimal marks.
- Reserve bridge capacity for quotes and remove disconnected clients from the direct quote and history wait queues.
- Share a browser memory budget across analytics, candle and prepared-snapshot caches. Add a paginated prepared-analytics API.
- Skip daily backtest returns across missing sessions and report volatility, payoff ratio, recovery factor and streaks.
- Lock Python dependencies, scan introduced Git revisions, and verify the generated frontend build in CI.

- Allow independent Long and Short positions on the same instrument and route closes by direction and lifecycle.
- Stream eligible Portfolio observations through a shared TradingView WebSocket and value rows, detail, and summary from the shared price.

- Recover an interrupted Portfolio submission directly from the SQLite ledger. Cancel an unresolved submission atomically before starting another.
- Use exchange session-close equity for intraday equity risk ratios and UTC day-close equity for intraday crypto ratios. Fetch separate warm-up history for bounded backtests.
- Generate fallback price ticks from decimal notation to get consistent values across JavaScript runtimes.
- Limit TradingView bridge queue depth and wait time, return structured overload errors, and spread transient retries with jitter.
- Run independent CI checks after earlier failures, add Windows backend coverage, and run browser journeys and bridge tests in separate jobs.
- Install launcher-managed Node dependencies from the checked-in lockfiles.
- Remove 11 generated backup fixtures from the Git index and extend the database and artifact guards.
