# Smart Screener verification

Read the [guide](smart-screener.md) for controls, calculations and constraints. The [matrix](screener-matrix.md) maps 223 registered filters to operators and source classifications.

## SuperView parity and BTCUSDT regression

The read-only Binance BTCUSDT replay used 2,190 four-hour bars ending at the 2027-01-02 04:00 UTC close, saved SuperView inputs, automatic threshold and chart-timeframe gaps. The original plain filter selected the last historical formation regardless of invalidation.

| Observation | Result |
| --- | --- |
| Event ID | `crypto:BINANCE:BTCUSDT/4h/Bullish FVG/1798689600/1798689600` |
| Gap | 50,150–50,862.22 on the 2026-12-31 04:00 UTC candle, confirmed at 08:00 UTC |
| Retirement | The 12:00 UTC candle traded to 49,645.02 and closed at 16:00 UTC. The chart removed the gap. |
| Age | 2,189 − 2,178 = 11 candles. This was the correct formation age. |
| Active output | One bullish gap at 45,666–46,698.36, age 60. The plain 50-candle condition fails. The explicit formation condition matches age 11. |

The result reproduced with identical settings and history. The native invalidation explains the missing drawing. The regression in `frontend/src/screener/parity.test.ts` uses a reduced fixture with flat filler around both gaps. Other cases compare the complete chart and headless histories and verify both the presence and absence of matches, including hidden and capped drawings, changes to a forming bar, aggregate completion and custom inputs across four intervals.

### Local parity checks

| Check | Result |
| --- | --- |
| Frontend | 287 passed across 48 files, including 10 new parity cases. The registry smoke test exercised 3,506 operator and comparison combinations. |
| Backend | 704 passed, 91 warnings, 86.06% combined statement and branch coverage |
| Browser | Full run 150 passed, 10 opt-in cases skipped, 6 warnings. After the final changes, all 17 screener and SuperView tests in `test_screener.py` and `test_superview.py` passed on the rebuilt client, including the new retired-gap journey. |
| Static checks | Production TypeScript and Vite build, ESLint with zero warnings, Ruff on the changed browser test and Git whitespace checks passed. |

The browser suite uses disposable market fixtures. Opt-in live services, real-app journeys and capture tests were skipped. The BTCUSDT investigation used cached observations, without modifying the local database. Confirmed links request the scan window again. SuperView checks the bounds, count and price basis, warns about dataset revisions and reports when the replay is unavailable. A live developing candle can change before the chart opens.

### Files changed for parity

| Area | Files |
| --- | --- |
| Shared calculator factory and native SMC output | `frontend/src/indicators/prepareStudies.ts`, `frontend/src/indicators/smc.ts` |
| Indexing, filter selection, data and evaluation times | `frontend/src/screener/snapshot.ts`, `frontend/src/screener/registry.ts`, `frontend/src/screener/scan.ts`, `frontend/src/screener/worker.ts` |
| Results, settings labels and chart handoff | `frontend/src/screener/Results.tsx`, `frontend/src/pages/ScreenerPage.tsx`, `frontend/src/pages/SuperViewPage.tsx`, `frontend/src/styles/screener.css` |
| Regression tests | `frontend/src/screener/parity.test.ts`, `frontend/tests/browser/test_screener.py` |
| Guide and verification | `docs/smart-screener.md`, `docs/screener-matrix.md`, `docs/screener-verification.md` |

The existing Squeeze Momentum and SuperTrend calculators, indicator formulas, server endpoints, preset schema and licensing terms are unchanged. The plain zone keys in existing presets now check active membership. Use the new formation keys to retain historical matches.

## Original release evidence

Tests ran on Windows with Python 3.12, Node 24 and the production client. SQLite and Playwright used disposable data. The Pine references informed the comparison and were kept outside the repository.

| Check | Result |
| --- | --- |
| Frontend | 276 passed across 47 Vitest files, including 13 screener tests |
| Backend | 704 passed with 86.10% statement and branch coverage combined, 91 warnings |
| Chromium | Full run 148 passed, 10 skipped, 6 warnings in 381.42 s. Separate final screener run 5 passed in 30.08 s |
| Build, TypeScript, ESLint | Passed with the production Vite build and zero-warning lint threshold |
| Python checks | Ruff, additional unsafe-operation checks and mypy passed |
| Repository checks | Secret guard, portable backup limit guard and npm high-severity audit passed |

### Browser evidence

The browser suite covers the workstation as well as the new route. Earlier failures identified a missing editable install in the disposable test environment, five-link navigation expectations and missing explicit labels on icon controls. The environment now installs the project. Navigation tests require all six links and check Smart Screener. The icon controls have accessible names. A transient Backtesting motion assertion passed on rerun without modifying that test. The rebuilt client passed a targeted native-page, screen and visual run with 26 passes and one skip. The full rerun passed all 148 executed tests with ten skips. It collected four screener tests. All five screener journeys passed in a separate run after a fifth test was added. The fifth test checks numeric sorting with 9 and 101, column visibility, JSON round trips and rejection of an invalid schema version.

### Acceptance checks

| Scenario | Evidence |
| --- | --- |
| One daily formation | A deterministic series with one confirmed bullish gap produced “Formed 3 candles ago · 1D” under an inclusive five-bar filter. |
| Four frames | A scan requests daily gap, four-hour support, hourly momentum and 15-minute CHoCH independently. A fifth duplicate rule shares its daily fetch. |
| Duplicates | Independent age assertions cover daily, four-hour, quarter-hour, weekly and monthly candles. The browser checks separate same-feature columns. |
| Nested matching | Tests exercise AND, OR, NOT, required conditions, disabled leaves, unknowns, threshold modes and ID collision rejection. |
| Lifecycle | Tests verify 35% penetration, 0.42% distance, consecutive touch consolidation, re-entry, a full boundary touch and strict penetration. A live fixture changes from absent to matching, then loses its provider. |
| Historical | An instant immediately before confirmation excludes the event. The close includes it unless delayed. The browser opens historical results in a paused SuperView replay. |
| Missing data | Unsupported required timeframes remain unknown under NOT. A missing crypto candle rejects the series. A trading-day fixture crosses July 4 and a weekend. |
| Parity | The same histories and settings run through SuperView's prepareStudies and the screener. The shared calculator suite compares event origins and availability, pivot labels, trends, displayed boxes and levels, classifications and all Squeeze points. |

The chart fixture advances through 300, 900 and 1,500 bars and then rewinds to 1,100. It exercises both FVG directions, BOS, CHoCH, pivot classes, OB breakouts, EQH/EQL and all four histogram classes and three squeeze states. Additional fixtures cover divergence at confirmed pivots, higher-timeframe gap confirmation, zero sign versus color, sweep versus rejection and previous periods. This verifies the tested histories. It does not establish exhaustive numerical agreement across providers, Pine versions or every input combination. The registry smoke test executes 3,452 operator/comparison combinations and checks structured output. It cannot by itself establish financial correctness for each predicate.

### Timings

The benchmark in `frontend/src/screener/query.test.ts` calls scanItem for 20 synthetic listings, 500 daily bars each, four simultaneous rules and an in-memory fetch function. It includes reconciliation, study evaluation, detail assembly and ranking. Three separate runs of the benchmark test measured 895, 1,167 and 1,069 ms cold and 117, 165 and 130 ms cached. The medians were 1,069 ms and 130 ms. Chromium regression testing was active on the same workstation. A run alongside the rest of the Vitest suite took 2,169 ms cold and 278 ms cached. This measures local processing under concurrent test load. It excludes real exchange latency, worker startup, provider throttling and DOM rendering. For independent measurements run `npm --prefix frontend test -- -t benchmarks --reporter=verbose` and inspect the cold and cached output. Timings depend on the machine and workload.

### Scope of verification

- Live Binance and Yahoo availability, full market throughput, historical constituent lists, exact original publication vintages and every exchange calendar were not independently verified. The all-listings option covers Tradely's active local provider catalogue, including discovered listings.
- The screener runs locally. It scans one selected query at a time. Alert delivery depends on page lifetime, browser permissions and scheduling. The test covers in-page transition detection. External OS notification delivery has not been verified.
- The built client uses bounded history and a virtualized scrolling table. There are no numbered pagination controls for results. The catalogue API paginates listing discovery.
- Local checks do not certify a hosted CI run, a cross-platform startup matrix, commercial-use rights or the profitability of the example presets.

## Original release files

| Change | Files |
| --- | --- |
| New API and backend test | `backend/app/api/screener.py`, `backend/tests/test_screener.py` |
| Updated API | `backend/app/api/market_data.py`, `backend/app/api/routes.py` |
| Updated client integration | `frontend/public/manus-routes.json`, `frontend/src/App.tsx`, `frontend/src/components/layout/workspaces.ts`, `frontend/src/indicators/smc.ts`, `frontend/src/pages/SuperViewPage.tsx`, `frontend/src/services/api.ts` |
| New view and stylesheet | `frontend/src/pages/ScreenerPage.tsx`, `frontend/src/styles/screener.css` |
| New files in frontend/src/screener | `Builder.tsx`, `Results.tsx`, `presets.ts`, `query.ts`, `registry.ts`, `scan.ts`, `snapshot.ts`, `useScan.ts`, `worker.ts`, `query.test.ts`, `snapshot.test.ts` |
| New browser tests | `frontend/tests/browser/test_screener.py` |
| Updated browser contracts | `frontend/tests/browser/test_icons.py`, `frontend/tests/browser/test_native_pages.py`, `frontend/tests/browser/test_workstation_visual.py` |
| New docs | `docs/smart-screener.md`, `docs/screener-matrix.md`, `docs/screener-verification.md` |
| Updated documentation | `README.md` |

The review captures are local artifacts in `.screenshots/screener/`. Set `TRADELY_SCREENSHOTS` to a separate output directory when running the screener browser tests to reproduce them. They contain synthetic market observations and are excluded from version control.
