# Backend improvements

No backend code changed in this overhaul. The task was a visual redesign, and the rule that the repository is the functional specification means market data, analytics, replay, backtesting and FIFO accounting are untouched.

## What was measured (no change made)

| Check | Result |
|---|---|
| Warm fixture latency | health 430 ms cold; watchlist 94 ms; news feed 623 ms |
| Candle lookup | `market_candles` has 238k rows; primary-key `(series_id, opened)` lookup 0.96 ms |
| Slow real query | None found under the warm cache |
| API calls per route | Unchanged versus `main` (16 / 9 / 20 / 8 / 9 / 7 for SuperView, Watchlist, Analysis, Portfolio, Backtesting, News) |
| Backend tests | Unchanged suite passing (see TEST_RESULTS.md) |

The only non-frontend source change is the addition of `/redesign_baseline/`, `/redesign_baseline_light/` and `/redesign_review/` to `.gitignore` so local review captures never enter the repository.

One frontend packaging change touches the build pipeline: the pre-paint theme bootstrap moved from an inline `<script>` in `index.html` / `preferences.html` to `public/theme-boot.js`, which is added to the explicit public-asset allowlist in `vite.config.ts`. Without this, the backend's `script-src 'self'` CSP blocked the inline script in production.
