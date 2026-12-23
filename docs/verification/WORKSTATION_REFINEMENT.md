# Tradely workstation verification

The baseline was clean main at `edae99fe6372470970f16c3f1ef4d1439af2153e`, verified against origin. Changes remain local. The application keeps the existing React shell, FastAPI services, SQLite database, chart library, strategies and ledger calculations.

## Results

The most consistent gains were local instrument search and fewer startup requests. The empty watchlist now issues one API request. Browser launch varied between runs. The measurements do not establish the requested 30–50% cold or 40–60% warm improvement. This is a tested set of changes with outstanding validation work.

[Open the desktop, mobile and populated chart comparison](refinement/index.html) · [File inventory](refinement/files.txt) · [Raw samples](refinement/samples.json)

## Issue resolution

| Issue | Severity | Root cause | Resolution | Verification | Status |
|---|---|---|---|---|---|
| Removal hid another listing | High | A symbol fallback could remove both exchanges from the UI cache | Restrict deletion to the canonical ID or full available legacy identity | NSE and BSE regression | Fixed |
| Stale instrument metadata | High | Invalidated requests could repopulate a cache after completion | Check request ownership before storing. Expire cached reads and clear dependent search and resolution entries | Late-response and cancellation tests | Fixed |
| Malformed replay bars | High | Finality and timestamps alone did not validate the supplied OHLC range and volume at the freeze boundary | Reject nonfinite OHLC, inconsistent ranges and invalid volume. Preserve immutable prefixes and authoritative close times | Replay reducer tests and interactive chart journeys | Fixed for covered cases |
| Stream recovery | High | A permanently closed EventSource has no automatic retry. A hung REST batch could block queued refreshes | Retry closed streams with bounded jitter, leave connecting streams to the browser, cancel on release and bound requests to 30 seconds | Fake timers, malformed batches, live fixture and cleanup tests | Tested with simulated failures |
| Duplicate warmup | Medium | A browser POST repeated backend startup and periodic reconciliation. An empty list fetched a snapshot manifest | Keep backend ownership and defer the hydrator until a populated watchlist arrives. Guard against stale synchronization completion | Resource timings and browser contract | Fixed for measured workload |
| Slow symbol search | Medium | Every lookup queried catalogue version and count and normalized the query per row | Check catalogue on snapshot reconstruction under a lock. Hoist query parsing and bound pure string caches | SQLite query plan, repeated HTTP requests and catalogue tests | Improved |
| Quote fan-out | Medium | Every hub notification rebuilt every consumer map | Subscribe to stable per-consumer snapshots, memoize rows with stable event handlers and reuse number formats | Snapshot identity, sorting, SSE and browser journeys | Improved, React commit counts unmeasured |
| Portfolio work | Medium | BigInt valuation repeated for unchanged positions. Empty arrays satisfied the live check | Retain one exact mark per immutable position using weak keys. Check freshness on each render. Show an empty ledger status | Long, short, precision and revised basis tests | Improved |
| Chart reads and idle work | Medium | A full timestamp index was allocated per series change and hover rerendered the parent | Binary search in a separate OHLC component, bounded validated timestamp cache and stable unchanged indicator settings | Chart profile, replay and timestamp tests | Improved, full history work remains |
| Countdown near pane edges | Medium | The renderer discarded partly clipped labels | Clamp the native pane label within the visible height, clear on expiry, preserve exchange offset, session checks and replay isolation | Marker tests and daily/weekly chart journey | Edge cases need more hardware coverage |
| Long trade tables | Medium | Every completed trade mounted simultaneously | Display 100 rows per page over the original results | Backtest journeys and production build | Large result paging needs additional interaction coverage |
| Hidden content | Medium | Hidden News tabs refreshed. Closed calendars constructed every date button | Pause refresh while hidden, refresh on return and mount the calendar on demand | News filters and calendar focus journeys | Implemented |
| Visual inconsistency | Medium | Gradient tokens, elevated shadows, dark-gray chart, clipped mobile selector and misleading empty chart labels | Solid surfaces, black plot, quieter borders, more readable table labels, smaller radii, wider selector and no empty SuperView chart | CSS, pixel and route checks | Improved |
| Global formatting | Low | Existing formatter drift across backend and scripts | Limit changes to the task and format the new benchmark | Baseline and current formatter comparisons | Open |

## Performance

Values are median / nearest-rank p95 in milliseconds unless indicated. The final paired measurements ran sequentially on this Windows host without simultaneous test suites. The order was final build followed by the archived baseline. Differences between short runs include machine load, filesystem caching and Playwright scheduling.

| Metric | Before | After | Median change | Measurement |
|---|---:|---:|---:|---|
| First backend launch | 4,855 | 4,735 | -2.5% | One disposable database per build |
| Backend restart | 5,905 / 5,998 | 3,782 / 4,321 | -36.0% | Three restarts |
| Watchlist, fresh context | 335 / 364 | 279 / 351 | -16.7% | Seven launches |
| Watchlist, warm context | 100 / 125 | 101 / 128 | +1.0% | Seven navigations |
| GET watchlist | 8.34 / 9.45 | 6.35 / 7.85 | -23.9% | 20 loopback requests |
| GET instrument search | 30.24 / 34.98 | 3.41 / 5.45 | -88.7% | 20 local BTCUSDT requests |
| Initial JavaScript, bytes | 372,607 | 357,184 | -4.1% | Entry plus module preloads |
| Cached return to SuperView | 405.5 / 448 | 317.5 / 373 | -21.7% | 20 navigations, click to frame |
| Crosshair frame gap | 16.7 / 16.8 | 16.7 / 16.8 | +0.0% | 180 pointer steps |
| Collected JS heap, MiB | 25.8 / 26.26 | 25.42 / 25.7 | -1.5% | 20 CDP samples |
| Initial API requests | 3 | 1 | −66.7% | Empty watchlist, resource timing |

The initial baseline measured 294 / 362 ms cold and 97 / 131 ms warm. An intermediate build measured 334 / 406 ms and 107 / 128 ms. A further baseline run overlapping a build measured 229 / 298 ms and 81 / 85 ms. These variations are large relative to the observed browser changes. Search was consistently faster. The initial baseline measured 27.71 / 31.63 ms and the intermediate build measured 5.23 / 6.46 ms.

The original Python import trace attributed roughly 1.61 s to FastAPI, 1.21 s to pandas and 0.81 s to yfinance. Importing Yahoo Finance now happens on first provider use, so some launch cost moves to that request. No backup, shutdown checkpoint or maintenance policy changed. SQLite reported `SCAN instruments` for the catalogue count on 174 seed rows. Keeping validation within the existing 30-second snapshot lifetime avoids two connections per repeated lookup. Explicit invalidation and forced reseeding remain available. External edits outside the service can take until snapshot expiry to appear. No schema changes were required.

The initial entry chunk fell from 320.83 to 305.41 kB and gzip from 101.60 to 96.63 kB. React and the preload helper remain in the initial graph. The chart library and five secondary workspaces already loaded on demand. The logo still accounts for approximately 188 kB of transfer on a fresh browser. No dependency was added or removed. No tracked glass implementation was found. The unrelated local LiquidGlassStyle folder was left alone. Vite regenerated the committed distribution as required by CI.

In the navigation profile, Chromium returned from News to SuperView 20 times using 10,000 fixture candles. The probe starts on link click and ends at the animation frame following the canvas and OHLC readout becoming available. Both builds issued exactly one history request across the entire run. The 317.5 ms median exceeds the 100 ms target. The chart still rebuilds its rendering surface and initializes studies on route entry. CDP sampled the market structure calculation as the largest remaining application hotspot. The changes avoid restoring an unbounded set of hidden chart instances. Crosshair frame gaps are consistent with 60 Hz during the recorded pointer sweep. This measurement does not cover FPS under a live exchange burst.

JavaScript heap after forced collection went from 24.02 to 25.70 MiB across the final run. The baseline went from 24.69 to 25.81 MiB. The median decreased slightly, while the final run still gained 1.68 MiB. Twenty returns cannot demonstrate long-term stabilization. The number formatter pool holds at most 48 entries, validated timestamps at most 16,384 entries, and instrument, search and resolution caches 128 entries each. Search results expire after 30 seconds, resolutions after five minutes and metadata after 24 hours. Portfolio query caches hold up to 64 results each. The new valuation memo retains one value per reachable ledger row and still checks the live quote deadline and currency independently.

## Method and reproduction

Run from the repository root with the locked Python environment, Playwright Chromium, frontend dependencies and a built production distribution. The baseline was also rebuilt and matched the committed distribution. To compare versions, use the same benchmark scripts in separate checkouts of the two revisions.

```powershell
Push-Location frontend
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run test
npm.cmd run build
Pop-Location
.venv/Scripts/python -m pytest
.venv/Scripts/ruff check backend scripts
.venv/Scripts/ruff format --check backend scripts
.venv/Scripts/python -m mypy
.venv/Scripts/python -m pytest frontend/tests/browser
.venv/Scripts/python scripts/benchmark_workspaces.py after
$env:TRADELY_PROFILE_ROUNDS = '20'
$env:TRADELY_PROFILE_OUTPUT = '.work/refinement/after'
.venv/Scripts/python -m pytest -s frontend/tests/browser/profile_navigation.py
```

Use `before` for the baseline. Startup measures process launch to the first successful root response with a fresh disposable SQLite file, followed by three process restarts on the same file. It excludes environment bootstrap, real provider discovery, streaming, backup and background watchlist jobs. On Windows, failed loopback connection attempts can add polling delay. API samples are HTTPX elapsed times on loopback with one warmup followed by 20 requests. They include server processing and local transport, with no external provider latency in the timed calls. Browser measurements start at navigation and end after Playwright observes the watchlist panel without its loading placeholder. Seven fresh browser contexts and seven same-page navigations isolate browser cache effects. Small samples make p95 sensitive to single slow runs.

The six routes were resized at 1366×768, 1280×720, 1920×1080, 2560×1440, 3840×2160, 3440×1440, 768×1024 and 390×844. Root scroll-width checks do not detect every possible clipped descendant. The gallery contains actual screenshots of the disposable first-run states at two sizes and a separate simulated chart. The browser fixture supplies deterministic market responses for interaction tests. No real portfolio or account was used.

## Checks and limits

| Check | Result |
|---|---|
| TypeScript, ESLint, Vite production build | Passed |
| Vitest | 240 passed in 41 files |
| Backend pytest | 520 passed with 29 warnings, including calendar dependency deprecations |
| Ruff lint, selected security rules and mypy | Passed. Mypy checked 88 source files |
| Ruff formatting | 113 files flagged both on the baseline and after changes. New benchmark passes formatting |
| Production Chromium journeys | 71 passed, 8 skipped on the full rerun. The final build repeated all cases in two groups with 45 and 26 passes and the same eight skips. |
| Screenshot comparison | All 26 PNGs decoded successfully in Chromium, including desktop, mobile and populated chart views |

The first browser pass caught a test expecting the prior 15 px corner radius. The deliberate 10 px panel token now has a matching assertion. Existing checks for gradients were replaced with solid color and no-gradient assertions. The synchronization test now checks that the browser avoids the duplicate POST and that backend progress remains queryable. The skipped cases cover seven opt-in real market scenarios and optional motion capture. The recorded reference cases used headless Chromium on loopback. This report distinguishes those results from live-provider verification.

The audit included a repository-wide programmatic inventory of 468 text files and focused review of startup, data, chart, replay, UI and test paths. It did not exhaustively inspect every source line. The existing history budget, series reconciliation, session calendars, provider WebSocket ingestion, strategy execution, risk rules, transaction confirmation, ledger storage and backup architecture were retained. No trading costs or strategy defaults changed. Existing financial tests and deterministic fixtures provide regression evidence within their coverage.

Still open are real-feed reconnection and latency, physical high-DPI and Windows scaling tests, assistive technology review, independent React commit profiling, isolated cached symbol switch percentiles, a multi-hour stability run, a full production-size ledger and historical database benchmark, and comprehensive review of every indicator and backtest workload. The measurements do not certify production readiness.
