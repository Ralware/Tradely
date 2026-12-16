# Tradely engineering report, 16 December 2026

## Executive summary

The clean checkout started at 5fb1fce. The difference from audit revision 9d33042 covered 94 frontend files and no backend files. The newer revision already removed the synchronization panel and introduced much of the chart, replay and dark-surface work. This change retains the background verification request, historical cache and worker lifecycle.

The highest-impact corrections are separation of signal and execution observations, cost-inclusive sizing, explicit venue assumptions, stricter equity provenance and recoverable experiment results. The app still runs on loopback with React, Lightweight Charts, FastAPI and SQLite. The SQLite schema stays at version 16. No user database migration, Git history edit, commit, push or deployment was performed. This report does not certify every production acceptance criterion.

## Issue resolution matrix

IDs follow the supplied request. Severity reflects the impact assessed during implementation. Paths are relative to backend/app or frontend/src unless specified otherwise. Test names refer to backend/tests, frontend unit tests and frontend/tests/browser. Previously resolved rows identify behavior already present at the starting revision.

| ID | Severity | Issue and cause | Implementation and primary files | Regression evidence | Status |
| --- | --- | --- | --- | --- | --- |
| 03 | Critical | Short bars entered rolling indicators before filtering | services/observations.py separates the clocks. services/backtest.py maps indices and retains stops, gaps and valuation. | test_backtest.py, test_research.py, test_market_overhaul.py | Resolved and verified |
| 04 | High | Generic quantities ignored instrument limits | core/models.py, services/execution.py and ExecutionFields.tsx require explicit rules for raw crypto. Adjusted equity venue fills are refused. No historical filter service. | Lot, tick, permission, minimum and venue browser tests | Partially resolved |
| 05 | Critical | Stop distance alone understated risk | execution.py and backtest.py include both side costs and entry capital. TradesTable.tsx reports R, utilization and gap loss. No borrow, funding or maker order simulation. | Costed stops, zero fees, cap, short and gap fixtures | Partially resolved |
| 06 | Critical | Strict adjustment guard covered India alone | api/backtesting.py checks all equity bases. Constant adjusted units avoid duplicate cash or split events. Provider metadata remains a dependency. | test_global_equity_basis_and_adjusted_benchmark, revised-split cache tests | Partially resolved |
| 07 | High | Legacy finality assumed US hours | core/candle_finality.py shares schedule logic with providers/yahoo_finance.py. NSE marked estimated. | Nine calendar cases, US holiday, continuous and incomplete bars | Partially resolved |
| 08 | High | Undefined ratios and fixed channel label | backtest.py, research/registry.py use null ratios, actual exit period and final liquidation close. Decimal ledger unchanged. | test_portfolio.py, test_backtest.py. No independent audit of every frontend formula. | Partially resolved |
| 09 | Medium | Inconsistent dark palette | styles/tokens.json aligns chart and surface colors and position candles. | test_workstation_visual.py pixel and canvas assertions | Resolved and verified |
| 10 | Medium | Sync panel and poll clutter | Already removed before this work. App.tsx still initiates verification. | Source review and visual assertions across routes | Previously resolved |
| 11 | Medium | Duplicate listing presentation | InstrumentHeader in SymbolSelector.tsx reused by AnalysisWorkspace and SuperViewPage. Small displays hide the expansion to preserve controls. | Overlay search and SuperView browser tests | Partially resolved |
| 12 | Low | Redundant hover text and watchlist requests | Removed duplicate refresh/settings hints. useWatchlist.ts returns the shared query. Collapsed navigation retains keyboard descriptions. | test_overlays.py, test_workstation_interactions.py | Partially resolved |
| 13 | Medium | Re-renders and motion | PortfolioPage.tsx stabilizes row references. Prior CSS handles reduced motion. | Sidebar reversal and canvas continuity browser checks. No complete animation profile. | Partially resolved |
| 14 | High | Render or import failure could hide navigation | WorkspaceBoundary.tsx encloses each route in AppShell.tsx. Lazy imports offer reload and render errors offer retry. | Aborted backtesting chunk and navigation to News | Resolved and verified |
| 15 | High | Chart and settings integrity | Existing catalog and chart controls retained. ResearchChart.tsx uses stable listener dependencies. | SuperView pane, package application and legacy tests. No exhaustive preference migration. | Partially resolved |
| 16 | Critical | Future information in replay | Existing frozen prefix and comparison alignment retained. SuperViewPage.tsx separates active replay state from live data. | researchIndicators.test.ts, optionalStudies.test.ts, test_superview.py. Full cross-market causality proof outstanding. | Partially resolved |
| 17 | High | Date control and viewport resets | Existing live-only date control, manual navigation and follow mode retained. | Replay selection, restart, movement and native chart browser cases | Previously resolved |
| 18 | Medium | Detached countdown and line | CurrentPriceMarker and CandleCountdown already use expected close and native chart coordinates. | CurrentPriceMarker.test.ts and live marker browser fixture | Previously resolved |
| 19 | Medium | Mixed API domains | api/routes.py delegates to backtesting, instruments, watchlist, portfolio and streaming. Shared quote and identity helpers extracted. Market and analytics remain together. | Compared 45 original path and method pairs. API and browser suites | Partially resolved |
| 20 | High | Database mixed domains and connection lifetimes | repositories/news.py and quotes.py share Database.connect. Explicit closing and validated migration backups. Ledger and catalogue still in core/database.py. | test_database.py, test_backup.py, test_instruments.py | Partially resolved |
| 21 | Medium | Oversized UI components | Extracted strategyParameters, datasetPolicy, venueRules, ExecutionFields, InstrumentHeader and WorkspaceBoundary. Large chart controllers remain. | TypeScript, unit and browser tests | Partially resolved |
| 22 | High | Successful JSON was cast without checks | financialResponse.ts validates key candle, quote, snapshot, portfolio, trade and parameter fields. quoteHub.ts checks stream values. Coverage is selective. | financialResponse.test.ts and browser fixtures | Partially resolved |
| 23 | High | SSE shared one REST allowance | core/local_access.py separates four budgets. api/streaming.py uses bounded queues and cancels producers. Blocking provider work cannot be interrupted mid-call. | Concurrent middleware and producer cleanup tests | Partially resolved |
| 24 | Medium | Chart and indicator cost | Stable chart effects retained, services/indicators.py processes finite Wilder runs and bounded CCI windows. | Canvas continuity, 10k chart, CPU benchmarks and parity comparison | Partially resolved |
| 25 | High | In-flight invalidation and stale results | technical_rating_cache.py checks ownership after invalidation. Backtest keys include availability, revision and basis. | In-flight first-request regression, existing SQLite and browser cache cases | Partially resolved |
| 26 | High | Worker and startup recovery | Existing launcher retained. Explicit SQLite closing and stream cleanup improved. | Windows disposable installation, corruption recovery and healthy restart. Other platforms unverified. | Partially resolved |
| 27 | Medium | Single embedded signal algorithm | research/registry.py exposes registration, parameters, requirements, decisions and stop distances. API exposes only Trend + Donchian. | Duplicate ID, parameter and strategy fixtures | Partially resolved |
| 28 | Medium | Draft settings crossed intervals | BacktestingPage.tsx isolates drafts and names presets per interval, keeping legacy presets loadable. | Browser switches 1D to 4H and back and recovers edited period | Resolved and verified |
| 29 | High | Results disappeared after reload | research/experiments.py stores hashed archives with inputs, result and source digest. API reopens them. Browser indexes 30 recent records. | Round trip, damage, bad ID and browser reopen | Resolved and verified |
| 30 | High | No formal out-of-sample runner | research/validation.py yields preregistered expanding trials, holdout, sensitivity results and seeded IID bootstrap. Single worker. No integrated study manager. | test_research.py checks holdout boundaries, cancellation, budget and failed trials | Partially resolved |
| 31 | High | SPA lacked a production script policy | core/local_access.py limits scripts, origins, frames and workers. Documentation routes retain their own assets. | Local access tests and production browser suite | Partially resolved |
| 32 | High | Backup permissions and migration reliability | backup/manager.py uses exclusive owner-only creation, api/backup_routes.py restricts roots, core/database.py checks copies before publishing. | Fresh restore, integrity, retention, migration, rollback tests. No process-kill fault injection. | Partially resolved |
| 33 | High | Historical exposure and scan gaps | Existing Git guards run over reachable history. CI adds targeted Ruff security checks. Findings remain in history. | See historical findings below | Partially resolved |
| 34 | Medium | Missing React lint and recovery gate | frontend/eslint.config.js and CI check hooks, promises, imports and unsafe constructs. | Lint, TypeScript, keyboard and import-failure browser tests | Partially resolved |
| 35 | Medium | Missing type and coverage gates | pyproject.toml, uv.lock and CI add incremental mypy and 75 percent combined floor. | Six files checked. Branch target not yet universal. | Partially resolved |
| 36 | High | Regression gaps | New financial, calendar, experiment, concurrency, validation and browser tests. | See verification record below | Partially resolved |
| 37 | Medium | Incomplete performance baseline | scripts/benchmark_research.py and CI measure multiple sizes. | CPU and browser samples below. No statistical regression threshold. | Partially resolved |
| 38 | Medium | Incomplete automation | .github/workflows/ci.yml retains existing matrix and pinned actions while adding checks. | Individual commands on Windows. Hosted matrix not run. | Partially resolved |
| 39 | Low | Obsolete code and generated assets | Removed duplicate finality and unused wrapper logic, regenerated frontend/dist, reviewed historical size. | Build, guards, diff and route checks | Partially resolved |
| 40 | Medium | Scattered documentation | README, docs index, methods, API, development, architecture, research, security and archive guides updated. Historical paths retained. | Local Markdown link targets checked. Historical prose may be obsolete. | Partially resolved |

## Financial verification

These are deterministic fixtures. They do not describe investment returns.

| Case | Inputs and expected outcome |
| --- | --- |
| Long stop | Equity 1,000 at 0.5 percent gives a budget of 5. Entry 100 and stop 98 with 8 bps commission and 2 bps slippage per side give 2.198 risk per unit. Quantity 2.27479526 has modeled loss 4.99999998148, within budget. Net R at the stop is −1. |
| Cost breakdown | Commission is 0.1584 times quantity. Slippage is 0.0396 times quantity. Both are charged once per side. |
| Capital cap | With 500 available, price 100 and 10 bps per side, the largest eight-decimal quantity is 4.99500499. |
| Short stop | Budget 10, entry 100, stop 102 and 10 bps imply 2.202 per unit and 4.54132606 units. |
| Trading limits | A maximum of 1.4 with a 0.25 lot step permits 1.25 units. Zero-cost whole units at entry 100, stop 98 and budget 5 give 2 units and modeled risk 4. |
| Session length | A 245-row input with one missing aggregate and one legitimate short bar gives 244 execution and 243 signal observations. The short bar fills the prior entry and can trigger its stop immediately. |
| Gap and drawdown | A long position of 2.5 units at 100 with stop 98 gaps to 90. Loss is 25, of which 20 is gap excess. The result is −5 R, a 2.5 percent drawdown and recovery factor −1. |
| Close exit | A seven-bar break on a completed signal closes at 99 on the following shortened bar with reason donchian_7_exit. A shortened high of 151 cannot ratchet the trailing stop. |
| Adjusted benchmark | Constant adjusted prices of 50 with 2-for-1, 1-for-2 and a dividend of 1 produce 0 percent price return. Cash dividends are excluded from this basis. Raw and unknown strict equity inputs are refused. |
| Ratios | Two 10 bps costs on a flat buy-and-hold path give approximately −0.1998002 percent. Short samples return null CAGR. A missing day is excluded from daily return pairs. |

## Performance

Windows, Intel Core i7-1185G7, Python 3.12.13. Both versions used the same local environment, hourly UTC synthetic prices and volumes, zero costs and no provider traffic. One warm-up and three measured runs per workload. Values are median elapsed milliseconds. Other processes and power state were not controlled.

| Bars | Indicators before | Indicators after | Backtest before | Backtest after |
| ---: | ---: | ---: | ---: | ---: |
| 10,000 | 710.61 | 90.40 | 710.40 | 206.54 |
| 20,000 | 1,413.76 | 136.52 | 1,118.35 | 362.42 |
| 50,000 | 2,159.50 | 287.31 | 3,387.37 | 864.02 |

Run `python scripts/benchmark_research.py` in the installed environment. The 38 indicator output columns were also compared exactly against revision 5fb1fce for 1,500 deterministic hourly rows generated with NumPy seed 42. This is a numerical parity check on that sample. The CPU measurements do not measure chart rendering.

### SuperView browser measurements

The production 10,000-bar browser test ran three times per version against disposable data, alternating the order of the original and updated build within pairs. The original version used the backend, browser fixtures and committed assets from 5fb1fce. The updated fixture adds required listing metadata. Both used the same local Chromium installation, fixed synthetic history and 10x replay setting. The figures below include browser automation overhead.

| Metric | Before, median | After, median |
| --- | ---: | ---: |
| Cold navigation to OHLC readout | 1,366 ms | 1,297 ms |
| Return from News to cached chart | 440 ms | 630 ms |
| Playback to end | 11,573 ms | 11,799 ms |
| Retained heap after collection | 22.5 MiB | 22.5 MiB |

Cached return rose by 190 ms in this sample. Before samples were 316, 667 and 440 ms. Updated samples were 630, 646 and 580 ms. Each test verified that the chart reused the cached history without another history request. The ranges overlap, and three repetitions with varying background load cannot establish the cause or statistical significance. Treat cache-return latency as a possible regression. Playback includes timer pacing and does not isolate per-step computation. No 20,000 or 50,000-bar browser, process memory, database growth or live-provider latency comparison was performed.

## Verification record

All commands ran on Windows with local development environments. The starting baseline was 376 passing backend tests with 76 percent rounded combined coverage and 219 passing frontend tests. Python was 3.12.13 and Node was 24.20.0. The final test suites used disposable SQLite files. Browser checks used the compiled FastAPI-served application and Chromium with deterministic provider fixtures.

| Command or check | Outcome |
| --- | --- |
| `python -m pytest --tb=short --disable-warnings --cov=backend/app --cov-branch --cov-fail-under=75 --cov-report=term --cov-report=json:.work/coverage-last.json` | 405 passed, 0 failed, 0 skipped, 671 warnings in 114.13 s. The warnings count is from pytest. The earlier 74.69 percent gate failure prompted new cases without changing the floor. |
| `ruff check backend scripts` | Passed |
| `python -m mypy backend/app/services/execution.py backend/app/services/observations.py backend/app/research` | Passed, six files. The rest of the backend was outside this incremental run. |
| `uv sync --locked --extra dev --extra browser --inexact` and locked launcher export | Installed local tools. Production requirements matched the export ignoring line endings. |
| `npm run lint` | Zero errors, eight React Hooks warnings concerning calculator reset keys, chart ref cleanup, dynamic dependencies and portfolio recovery. |
| `npm run typecheck` and `npm test` | TypeScript passed. Vitest passed 220 tests in 37 files, 0 failed, 0 skipped. |
| `npm run build` | Successful. Regenerated production assets remain in the working tree. |
| `python -u -m pytest frontend/tests/browser -v --tb=short --disable-warnings -rs` | 70 passed, 0 failed, 8 skipped, 146 warnings in 157.73 s. Seven skips require a real running instance and one is the opt-in recording. |
| `python scripts/verify_startup_recovery.py --launcher bat --python-version 3.12` | Three launches passed. Fresh install, damaged package metadata recovery, then healthy restart. The disposable financial sentinel was byte-identical. |
| `npm audit --audit-level=high` and `python -m pip_audit --strict --disable-pip --require-hashes -r requirements.txt` | No known vulnerabilities reported by either audit at execution time. |
| `python scripts/check_secrets.py` and `python scripts/check_backup_limits.py` | Existing Git index passed. A separate working-tree pass also checked modified and new files with the guard functions. |
| `ruff check backend/app --select S102,S307,S506,S602,S605,S113,S324` | Passed. A separate S608 diagnostic found 22 dynamically constructed SQL statements. Reviewed cases use schema identifiers, fixed expressions and parameter placeholders. This is not an exhaustive injection audit. |
| `python scripts/check_secrets.py --range HEAD` and `python scripts/check_backup_limits.py --history` | Historical scans flagged files. See below. |
| `git diff --check` and local Markdown file target checks | Passed. Anchor accuracy and external links were not comprehensively checked. |

The first production browser run failed 21 cases. The new palette changed expected RGB values, stricter response checks rejected incomplete test fixtures and CSP rejected string-based polling. Tests now assert the new colors, use explicit instrument symbols and unavailable prices, and use native locator assertions for the affected waits. The application script policy still excludes unsafe evaluation. No existing test was disabled.

### Coverage

Combined statement and branch coverage was 77.43 percent. Statements alone were 7,783 of 9,613. Branches alone were 1,932 of 2,934 or 65.85 percent. The longer-term 90 percent branch target has not been met across all financial modules.

| Module | Branches covered |
| --- | ---: |
| Execution sizing | 18 / 18 |
| Observation alignment | 18 / 20 |
| Backtest | 61 / 74 |
| Portfolio service | 68 / 74 |
| Candle finality | 28 / 32 |
| Sessions | 20 / 24 |
| Local access middleware | 46 / 52 |
| Database | 116 / 156 |
| Backup restore | 70 / 82 |
| Validation | 24 / 28 |

### Historical findings

The secret guard reported 30 historical matches, including archive and database signatures. Six possible assignment matches include two in a saved web page and script and four in vendored documentation or type declarations. These are candidates, not confirmed working credentials. The path scan independently identified the old environment file, SQLite and journals, six portable backups, test artifacts and generated dependency trees. See [locations and remediation](../security/README.md). No private values are reproduced. Only an authorized repository owner should coordinate remediation involving other clones or the remote.

Packed Git objects occupied 199.54 MiB locally. The largest inspected historical blobs included a 92,465,800-byte five-minute CSV, a 70,177,092-byte optimization results CSV and a 41,636,703-byte frontend ZIP. No historical object was removed.

## Repository changes

The React/Vite application, FastAPI API, SQLite persistence and local-first model remain. News and quote persistence use dedicated repository classes. The API composes extracted routers under its original prefix. The simulator uses registered decisions and an independent execution clock. New experiment files sit beside the database, outside the static asset tree. There is no schema change. The new archives do not change legacy portable backup or restore formats.

New development dependencies are ESLint, typescript-eslint, eslint-plugin-react, eslint-plugin-react-hooks and mypy. No new runtime framework, hosted service or production dependency was introduced. The CI platform matrix and pinned actions were retained. The following inventory includes generated chunk replacements.

### Created (47)

- `backend/app/api/backtesting.py`
- `backend/app/api/instruments.py`
- `backend/app/api/portfolio.py`
- `backend/app/api/quote_payload.py`
- `backend/app/api/shared.py`
- `backend/app/api/streaming.py`
- `backend/app/api/watchlist.py`
- `backend/app/repositories/__init__.py`
- `backend/app/repositories/news.py`
- `backend/app/repositories/quotes.py`
- `backend/app/research/__init__.py`
- `backend/app/research/experiments.py`
- `backend/app/research/registry.py`
- `backend/app/research/validation.py`
- `backend/app/services/execution.py`
- `backend/app/services/observations.py`
- `backend/tests/test_research.py`
- `docs/architecture/README.md`
- `docs/archive/README.md`
- `docs/research/README.md`
- `docs/security/README.md`
- `docs/verification/OVERHAUL_2026_12.md`
- `frontend/dist/assets/AnalysisPage-B-in9oF3.css`
- `frontend/dist/assets/AnalysisPage-CnZefMbY.js`
- `frontend/dist/assets/BacktestingPage-CHYJzM0Q.js`
- `frontend/dist/assets/Badge-NiodtOh6.js`
- `frontend/dist/assets/DateField-DKnBV6qh.js`
- `frontend/dist/assets/Field-DtKxbBqx.js`
- `frontend/dist/assets/NewsPage-BhmHUCF4.js`
- `frontend/dist/assets/PortfolioPage-_PIjFvYy.js`
- `frontend/dist/assets/Select-rrWeOtIQ.js`
- `frontend/dist/assets/Stat-C7yyl_27.js`
- `frontend/dist/assets/SuperViewPage-BOEy7oWW.css`
- `frontend/dist/assets/SuperViewPage-BcfFTr2Q.js`
- `frontend/dist/assets/chartDisplay-CXo0yRPY.js`
- `frontend/dist/assets/index-BRmr9x9W.css`
- `frontend/dist/assets/index-O5yIf8aC.js`
- `frontend/dist/assets/newsService-BTnR0Qg9.js`
- `frontend/eslint.config.js`
- `frontend/src/components/backtesting/ExecutionFields.tsx`
- `frontend/src/components/layout/WorkspaceBoundary.tsx`
- `frontend/src/services/datasetPolicy.ts`
- `frontend/src/services/financialResponse.test.ts`
- `frontend/src/services/financialResponse.ts`
- `frontend/src/services/strategyParameters.ts`
- `frontend/src/services/venueRules.ts`
- `scripts/benchmark_research.py`

### Modified (67)

- `.github/workflows/ci.yml`
- `.gitignore`
- `README.md`
- `backend/app/api/backup_routes.py`
- `backend/app/api/market_intelligence_routes.py`
- `backend/app/api/routes.py`
- `backend/app/backup/manager.py`
- `backend/app/core/candle_finality.py`
- `backend/app/core/config.py`
- `backend/app/core/database.py`
- `backend/app/core/local_access.py`
- `backend/app/core/models.py`
- `backend/app/providers/yahoo_finance.py`
- `backend/app/services/backtest.py`
- `backend/app/services/indicators.py`
- `backend/app/services/technical_rating_cache.py`
- `backend/tests/test_api.py`
- `backend/tests/test_backtest.py`
- `backend/tests/test_local_access.py`
- `docs/API_REFERENCE.md`
- `docs/BACKTESTING_METHODOLOGY.md`
- `docs/DEVELOPMENT.md`
- `docs/README.md`
- `docs/workspaces/BACKTESTING.md`
- `frontend/dist/index.html`
- `frontend/package-lock.json`
- `frontend/package.json`
- `frontend/src/components/analysis/AnalysisWorkspace.tsx`
- `frontend/src/components/analysis/IndicatorSettings.tsx`
- `frontend/src/components/analysis/PriceRangeDashboard.tsx`
- `frontend/src/components/analysis/ProvisionalRating.tsx`
- `frontend/src/components/analysis/StockNewsPreview.tsx`
- `frontend/src/components/charts/ResearchChart.tsx`
- `frontend/src/components/charts/drawing/DrawingTools.tsx`
- `frontend/src/components/charts/drawing/useChartDrawings.ts`
- `frontend/src/components/charts/liveCandleUtils.test.ts`
- `frontend/src/components/instruments/SymbolSelector.tsx`
- `frontend/src/components/layout/AppShell.tsx`
- `frontend/src/components/tables/TradesTable.tsx`
- `frontend/src/contexts/SelectedInstrumentContext.tsx`
- `frontend/src/hooks/useApi.ts`
- `frontend/src/hooks/useInstrumentSearch.ts`
- `frontend/src/hooks/useWatchlist.ts`
- `frontend/src/pages/AnalysisPage.tsx`
- `frontend/src/pages/BacktestingPage.tsx`
- `frontend/src/pages/PortfolioPage.tsx`
- `frontend/src/pages/SuperViewPage.tsx`
- `frontend/src/pages/WatchlistPage.tsx`
- `frontend/src/services/api.ts`
- `frontend/src/services/backtestService.ts`
- `frontend/src/services/cacheDiagnostics.ts`
- `frontend/src/services/datasetIdentity.ts`
- `frontend/src/services/quoteHub.ts`
- `frontend/src/styles/analytics.css`
- `frontend/src/styles/symbol-selector.css`
- `frontend/src/styles/tokens.json`
- `frontend/src/types/api.ts`
- `frontend/tests/browser/conftest.py`
- `frontend/tests/browser/test_chart_transitions.py`
- `frontend/tests/browser/test_journeys.py`
- `frontend/tests/browser/test_overlays.py`
- `frontend/tests/browser/test_superview.py`
- `frontend/tests/browser/test_workspace_refresh.py`
- `frontend/tests/browser/test_workstation_interactions.py`
- `frontend/tests/browser/test_workstation_visual.py`
- `pyproject.toml`
- `uv.lock`

### Removed (17)

- `frontend/dist/assets/AnalysisPage--dXu-Hq8.js`
- `frontend/dist/assets/AnalysisPage-BW7pEk8O.css`
- `frontend/dist/assets/BacktestingPage-DqsZtdkC.js`
- `frontend/dist/assets/Badge-DuM8dsth.js`
- `frontend/dist/assets/DateField-DSu-KLFN.js`
- `frontend/dist/assets/Field-ITXSTKEU.js`
- `frontend/dist/assets/NewsPage-BtoMS2Xh.js`
- `frontend/dist/assets/PortfolioPage-BsciYq2n.js`
- `frontend/dist/assets/Select-BGqGIMvv.js`
- `frontend/dist/assets/Stat-DNxREZuy.js`
- `frontend/dist/assets/SuperViewPage-2zwsteuh.js`
- `frontend/dist/assets/SuperViewPage-Rk2HeLrz.css`
- `frontend/dist/assets/chartDisplay-BdLbzh5-.js`
- `frontend/dist/assets/index-CmH0Xwq9.js`
- `frontend/dist/assets/index-afrvRMe3.css`
- `frontend/dist/assets/liveCandleUtils-G4YKYjGM.js`
- `frontend/dist/assets/newsService-DfWXWe7S.js`

## Remaining risks and decisions

- Provider histories, exceptional venue schedules and future revisions were not independently reconciled against exchanges. NSE uses an estimated BSE calendar. Synthetic checks verify the accounting policy, not the accuracy of third-party adjustment histories.
- Venue rules are explicit user assumptions on raw crypto. Adjusted equity histories cannot support raw venue fills. Gap or forced liquidation may fall below the assumed minimum notional. Depth, maker orders, funding, borrow, margin calls, taxes and intrabar price paths remain unmodeled.
- The validation runner is a Python research interface. It is sequential, supports cancellation between trials and yields all outcomes. It does not automatically persist a study, build a point-in-time universe, perform statistical significance testing or prevent a researcher from rerunning a holdout. No optimized results are claimed.
- Experiment archives retain results and fingerprints but cannot recover a provider revision that is no longer available. Directories can grow, and portable ledger backups exclude these records. Preserve them separately. The UI indexes 30 recent IDs. There is no automatic deletion.
- Runtime checks cover selected high-impact fields. Some API surfaces still use type assertions. Larger market, analytics, database and chart modules remain. Retry after a lazy import failure reloads the app and can discard unsaved view state.
- No hosted CI run, cross-platform launcher verification, production provider run, interrupted-process restore simulation or comprehensive memory and database growth study was performed. Quantitative timings are local samples. Treat the historical data exposure as unresolved until reviewed privately.
- No authorization was assumed for remote publication, credential changes, history rewriting or deleting stored records. These require separate decisions.
