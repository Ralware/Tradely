# Frontend interaction verification

The verification browser uses the production build served by FastAPI on loopback. Each browser run has a disposable SQLite database. Candle, quote, and news fixtures reproduce loading, provider failures, and transaction sequences without using the user's ledger. The test browser records unhandled page errors. Each case has its own write-rate window, using the middleware's injectable test clock on the shared fixture server. Existing backend tests exercise the production rate limit.

## Verification results

| Check | Result |
| --- | --- |
| TypeScript and Vite production build | `npm run typecheck` and `npm run build` passed. |
| Vitest | 175 passed across 28 files. |
| Chromium | 56 passed. The opt-in capture was skipped by default and passed when run separately. |
| Microsoft Edge | 19 focused checks passed for navigation, Analytics, overlays, and workspace refresh. |
| Backend Pytest | 378 passed. Coverage includes transaction accounting, market-data policy, and loopback request protection. |
| Ruff and Git diff check | Passed for backend, scripts, and the added browser tests. |

The browser suite exercises keyboard focus and accessibility roles. Hardware mobile browsers, screen readers, and the legacy popover fallback remain outside the executed checks. The locked Python dependencies emitted deprecation warnings during the backend and browser runs.

## Regression coverage

| Interaction | Coverage |
| --- | --- |
| Desktop navigation | Reversed an in-progress sidebar width change, checked icon position and stored preferences, preserved the active Analytics route and its canvas, and exercised collapsed hover and keyboard tooltips. |
| Mobile navigation | Opened from the keyboard, verified active-link focus, dismissed with Escape, restored the opener, navigated to another route, and resized to desktop with the drawer open. Layout checks span 320–1920 px. |
| Route loading and history | Held a lazy-loaded chunk, checked the contextual placeholder and persistent sidebar, and exercised browser back, forward, route aliases, and blocked local storage. |
| Analytics and the market feed | Switched cached and pending timeframes, delayed canonical instrument resolution, injected optional interval failure, resized the right rail, checked viewport persistence, exercised indicator controls, and checked countdown, open comparison, and waveform lifecycle. |
| Watchlist and Portfolio | Tested keyboard instrument selection and row actions, failed list refresh retention, long and short transactions, native confirmation, detail chart continuity, and the transaction draft during background data changes. Vitest covers watchlist sorting. |
| News and Backtesting | Tested date and instrument filters, an out-of-order news page, provider failure and retained headlines, keyboard configuration disclosure, and navigation during a pending backtest. |
| Visual regression | Captured rendered pixels for the black rail and header, panel separator and active marker. Checked the chart geometry, responsive drawer bounds, and collapsed and expanded shell on the major routes. |

## Visual evidence

| View | Baseline | Revised |
| --- | --- | --- |
| Watchlist | [Before](engineering/frontend-motion/before/watchlist.png) | [After](engineering/frontend-motion/after/watchlist.png) |
| Analytics | [Before](engineering/frontend-motion/before/analytics.png) | [After](engineering/frontend-motion/after/analytics.png) |
| Portfolio | [Before](engineering/frontend-motion/before/portfolio.png) | [After](engineering/frontend-motion/after/portfolio.png) |
| Backtesting | [Before](engineering/frontend-motion/before/backtesting.png) | [After](engineering/frontend-motion/after/backtesting.png) |
| News | [Before](engineering/frontend-motion/before/news.png) | [After](engineering/frontend-motion/after/news.png) |
| Instrument search | [Before](engineering/frontend-motion/before/instrument-search.png) | [After](engineering/frontend-motion/after/instrument-search.png) |
| Mobile Watchlist | [Before](engineering/frontend-motion/before/watchlist-mobile.png) | [After](engineering/frontend-motion/after/watchlist-mobile.png) |
| Missing route | [Before](engineering/frontend-motion/before/missing-route.png) | [After](engineering/frontend-motion/after/missing-route.png) |

Revised interaction states include the [expanded Analytics sidebar](engineering/frontend-motion/after/analytics-expanded.png), [mobile navigation drawer](engineering/frontend-motion/after/navigation-mobile.png), [portfolio positions](engineering/frontend-motion/after/portfolio-positions.png), [close-position confirmation](engineering/frontend-motion/after/portfolio-close.png), [backtest results](engineering/frontend-motion/after/backtesting-results.png), and [news feed with fixture headlines](engineering/frontend-motion/after/news-headlines.png).

The recordings are in `.work/frontend-motion/before/interaction-walkthrough.webm` and `.work/frontend-motion/after/interaction-walkthrough.webm`. Desktop captures use 1440 × 900. Mobile captures use 390 × 844. The browser test suite checks pixels and geometry so it can run across environments with different default system fonts.

To generate new captures, build the frontend and set `TRADELY_MOTION_CAPTURE` to a writable directory while running the single `test_capture_motion_evidence` Playwright case. [Capture runner](../frontend/tests/browser/test_workstation_visual.py)
