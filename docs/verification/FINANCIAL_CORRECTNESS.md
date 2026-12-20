# Financial regression evidence

The baseline is f892007. Reproducers use synthetic fixtures in backend/tests/test_verified_history.py, test_api.py, test_backtest.py and test_research.py. They demonstrate model behavior and make no investment claims.

## Coverage before simulation

The API defaults to strict_verified. The shared coverage module enumerates continuous UTC windows or regular exchange segments including lunch breaks and early closes. Weekly labels use Monday. The requested end is inclusive by UTC date. The effective cutoff excludes later closes and forming observations. A dated request needs the configured number of full signals before evaluation. Strict coverage rejects unexpected durations, absent windows, unresolved range issues, unverified execution bases and unsupported or estimated calendars. The API stores coverage evidence on success. Exploratory results carry a warning and affected ranges. A missing prefix can produce a warm-up deficit without an exact missing count when no earlier boundary is known.

The synthetic bullish sequence loses 5 on 1,000 with the low at row 222. Removing that row leaves the unchecked numerical kernel at break-even. The strict gate rejects the deletion. A dated API test removes two rows including the final completed day and checks the 409 response and two exploratory ranges. The US session fixture admits July 3, 2025 at 17:00 UTC, skips July 4 and the weekend, then resumes July 7. Partial intraday bars can execute orders but cannot supply signals.

## Execution and accounting

1. Apply the active static or dated rules. Recheck outstanding positions on rule changes. A previously signalled market exit has opening precedence. Otherwise protection uses the stop or a worse opening gap.
2. Enter only on the next open from a completed full-duration setup while flat. A bar with an exit cannot re-enter. Check the new position against that bar's range immediately. Update trailing protection only for subsequent bars.
3. Mark at each available close. The first point is starting capital at the first eligible open. Final liquidation replaces the final mark. Daily equity execution uses the session open while the label identifies the provider row.
4. For price P, protective stop S and combined rate c, unit risk equals abs(P − S) + c(P + S). Cap size by the lesser of risk budget divided by unit risk and allocated equity divided by P(1 + c). Floor to step using Decimal. A 200-case seeded test checks both limits within 1e-8. Commission and slippage default to zero.
5. Gross P&L is signed quantity times the price change. Settlement deducts each side's fees and modeled slippage once. Marked open positions include estimated round-trip costs. Unexpected gaps can exceed planned risk. Nonpositive equity blocks further entries. Off-tick or below-minimum exits abort the simulation under both static and dated rules. There is no assumed residual liquidation.
6. A gap at the open has known time. A range-only stop has no exact time or duration. Record the observation and bounds. Average duration is unavailable when any trade time is uncertain. Same-bar stops previously reported zero hours.

## Interpretation

The metrics module computes peak-to-close drawdown, time underwater in bars, cost-adjusted benchmark, annualized volatility, Sharpe, Sortino, Calmar, streaks, fee totals and trade distributions. See [methodology](../BACKTESTING_METHODOLOGY.md). Daily samples use session labels to select the closing valuation. Weekly changes spanning gaps are omitted. Zero denominators yield null. Net and gross profit factors use separate P&L series. Tail diagnostics include percentiles, largest loss and gain, share of positive P&L, and totals excluding one or three winners. No intrabar drawdown path, funding, borrowing, taxes, leverage or market impact is inferred.

The strategy-specific columns match the full indicator service on default and custom parameters and remain unchanged on the tested prefix. Walk-forward training uses only closed rows through the boundary. The bootstrap assumes independent trades. A corrected threshold does not establish significance. The portfolio suite separately covers Decimal accounting, FIFO, long and short closes, signed previews, cancellation, retries and recovery. No live portfolio was recalculated.
