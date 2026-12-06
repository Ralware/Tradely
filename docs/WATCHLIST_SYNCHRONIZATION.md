# Watchlist synchronization

At startup the backend creates one synchronization identity per supported watchlist series. Daily requests receive higher initial priority. The durable analytics queue uses SQLite claims and worker leases. The primary worker and additional workers partition crypto and equity access when the configured worker count allows it.

Adding an instrument queues its supported intervals and makes it eligible for future stream subscriptions. Removal cancels queued watchlist work, releases subscriptions and retains history. An in-flight request can finish and persist valid data. Re-adding the listing reuses the same series.

While running, the backend periodically checks market and provider freshness. Binance streams update native klines continuously and REST repairs accessible history after disconnects. Yahoo polling slows outside regular sessions. Failed work preserves history and uses bounded retries. Opening the frontend requests a verification scan against the same durable queue.

The analytics screen shows the market sync summary and an expandable series view. `POST /api/market/synchronization` accepts a whole-watchlist request, an instrument and interval, an explicit rebuild flag, or a requested history depth in days for a selected series. History targets are durable and extend existing coverage within provider availability. Sync operates while the backend process is running.
