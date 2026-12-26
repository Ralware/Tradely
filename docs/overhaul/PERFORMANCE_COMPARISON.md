# Performance comparison (main vs this branch)

## Method

Both builds were produced with `npm run build` (Vite 7, production). `main` (8e45341) was built in a separate git worktree and served by a second FastAPI instance on the same local fixture database; this branch's build was served by the first instance. After warming both backends (three watchlist requests each), each route was captured three times with headless Chromium at 1440x900, dark theme, in alternating order (baseline, current, baseline, ...). The table shows the median of the three runs. "Render" is the time from navigation start until the first `requestAnimationFrame` after the route's content is present; "paint FCP" is the browser's First Contentful Paint; "max API" is the slowest API response observed during the capture (fixture backend, cold provider cache).

## Bundle size

| Asset | main | branch | Change |
|---|---|---|---|
| `index-*.js` (shell) | 309.11 kB (97.89 gz) | 312.69 kB (99.06 gz) | +3.58 kB (+1.17 gz) |
| `index-*.css` (global) | 49.21 kB (10.23 gz) | 72.12 kB (13.19 gz) | +22.91 kB (+2.96 gz) |
| `charts-*.js` | 187.38 kB | 187.38 kB | 0 |
| `SuperViewPage-*.js` | 138.29 kB | 138.61 kB | +0.32 kB |
| `AnalysisPage-*.js` | 85.25 kB | 86.06 kB | +0.81 kB |
| `AnalysisPage-*.css` | 22.83 kB (4.54 gz) | 29.09 kB (5.22 gz) | +6.26 kB (+0.68 gz) |
| `SuperViewPage-*.css` | (in global) | 17.23 kB (3.36 gz) | extracted route CSS |

The global CSS growth comes from the new token layer, TradingView component geometry and the news layout. The theme bootstrap moved from an inline script to `public/theme-boot.js` (about 0.5 kB) so the production CSP allows it.

## Route timings (medians of three runs)

| Route | Render main | Render branch | FCP main | FCP branch | Max API main | Max API branch |
|---|---|---|---|---|---|---|
| SuperView | 2156 ms | 1813 ms | 288 ms | 320 ms | 4468 ms | 4512 ms |
| Watchlist | 4990 ms | 4781 ms | 76 ms | 64 ms | 4482 ms | 4264 ms |
| Analysis | 1390 ms | 1423 ms | 64 ms | 40 ms | 4392 ms | 4426 ms |
| Portfolio | 879 ms | 883 ms | 64 ms | 64 ms | 357 ms | 365 ms |
| Backtesting | 1677 ms | 1692 ms | 40 ms | 68 ms | 1160 ms | 1173 ms |
| News | 973 ms | 1058 ms | 68 ms | 44 ms | 458 ms | 528 ms |

All differences are within run-to-run noise on this machine; route render time is dominated by fixture API latency (first cold fetch of candles and analytics), not by rendering. The API call counts are identical on every route (SuperView 16, Watchlist 9, Analysis 20, Portfolio 8, Backtesting 9, News 7), confirming that no new requests were introduced.

## Browser console

Production captures with this branch report zero app console errors. The News route logs 10 CSP violations for remote news thumbnails (`img-src 'self' data: blob:`), which the backend's Content-Security-Policy blocks; this is pre-existing on `main` and unchanged.
