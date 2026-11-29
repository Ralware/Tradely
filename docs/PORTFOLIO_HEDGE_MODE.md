# Portfolio hedge mode and live pricing

## Root causes and changes

The preview route, database write validator, and FIFO replay all prohibited an open position in the opposite direction. The portfolio also selected detail and list rows by instrument alone. Pricing used repeated quote snapshots, and detail could keep a numerical snapshot valuation after the position row stopped accepting the quote.

The ledger now indexes accounts by canonical instrument, direction, and native currency. A direction's first opening transaction identifies its lifecycle. Closing requests can carry that ID so stale dialogs cannot close a newly reopened position. The detail endpoint accepts a direction and reports ambiguity if both directions are open. The browser uses direction-aware identities for rows, selection, and detail caches. The quote hub retains shared observations by instrument.

Open, Increase, and Close use a shared presentation vocabulary. Position Details reuses the Position History table and uses the same mark as the selected Open Positions row and native-currency summary. Its chart includes position activity and updates the verified Market Price line without rebuilding the candle series on each tick.

## Accounting and migration

Schema 12 adds direction and action columns and backfills the four historical intents inside the existing transactional migration. The initializer makes a safety copy before changing a pre-existing database. The migration preserves the transaction IDs, original intents, prices, exact decimal columns, and request fingerprints. Portable backups still carry the ledger and accept older rows without direction or action. Current tests use disposable databases. The production database will migrate when the updated application starts.

The same FIFO engine allocates Entry Fees to lots and charges Exit Fees on close. Average Entry Price uses the gross price of the remaining lots. Unrealized P&L subtracts remaining Entry Fees through the fee-adjusted basis. Realized P&L includes allocated Entry Fees and recorded Exit Fees. The browser marks positions using exact decimal quantity, basis, and price strings before converting for display. Existing numeric API projections remain available. Previously rounded provider or historical values retain their original precision.

The ALGOUSDT backend regression created a 12,870 Short at 0.0777 USDT, then a 10,000 Long at 0.075 USDT. It verified separate histories, a single shared quote request, and independent increases and closes. The real-provider attempt used an isolated ledger and the current provider observation. The recording freshness rule rejected that observation, so the live-provider commit remains unverified.

## Quote path and measurements

Active Portfolio instruments request an SSE feed through FastAPI. FastAPI forwards bridge observations immediately. The loopback bridge shares one persistent upstream TradingView WebSocket, reference-counts symbols, rejects duplicate and older observations, and reconnects with bounded backoff. The vendor client handles heartbeat replies and disconnects inactive sockets. The backend keeps live marks in memory and retains the existing fallback snapshot cycle. Browser changes are grouped per animation frame. The backend publishes separate transaction and valuation eligibility and expiration times.

| Check | Result |
| --- | --- |
| Local bridge fixture to two Open Positions marks and selected Position Details in Chromium | 31 ms in the full suite and 50 ms in a focused run. Both met the 1 s assertion. |
| Genuine TradingView to the loopback bridge | Initial sample arrived in 334 ms for the mixed-symbol probe and 410 ms for the two-crypto probe. These are connection-to-first-observation times. |
| Genuine crypto event count in the roughly 10 s observation window | BTCUSDT produced 9 events and ALGOUSDT produced 1. |
| Provider observation age | ALGOUSDT was 4.94 s old in one probe and about 89.8 s in another. The BTCUSDT median was about one second ahead of the local clock, which indicates timestamp skew and cannot measure transmission latency. |
| Anonymous NSE entitlement | RELIANCE reported a delayed streaming mode indicating a 900 s delay. |
| Anonymous international equity entitlement | AAPL reported streaming mode and returned an older out-of-session observation. The probe did not establish permission or latency during a live session. |

The stream carries last-price observations. Dedicated native exchange WebSockets, authenticated equity entitlement verification, futures mark and index prices, funding, and inverse contract accounting remain open. Market data rate, receipt latency, and valuation eligibility can differ. The new pipeline limits active priority subscriptions to 100 symbols per browser SSE connection and 256 unique symbols at the bridge. Larger sets continue on snapshot delivery. Long-run CPU and memory performance, cross-tab browser connection deduplication, and sustained live end-to-end latency remain unmeasured.

## Verification and files

Local checks passed 310 backend tests, 159 frontend tests, 25 Chromium journeys, and 5 bridge tests. The frontend production build and Ruff passed. The existing signed preview, revision check, idempotency validation, and lost-response recovery are covered. GitHub Actions has no result for these working-tree changes.

- Backend accounting and migration live in `core/models.py`, `core/database.py`, `core/trading_rules.py`, `services/portfolio.py`, `services/transaction_confirmation.py`, and `backup/restore.py` under `backend/app`.
- The live path changes `backend/app/api/routes.py`, `backend/app/core/config.py`, `backend/app/services/quotes.py`, `tradingview-bridge/server.mjs`, and the new `tradingview-bridge/live-quotes.mjs`.
- Frontend changes cover `PortfolioPage`, the Portfolio components and chart, `TransactionsTable`, `portfolioService`, `quoteHub`, `useQuotes`, and the position terminology, quote quality, valuation, and API type modules. The production bundle was rebuilt.
- Regression coverage was added or updated in the portfolio, transaction, database, backup, valuation, bridge, and browser suites.
