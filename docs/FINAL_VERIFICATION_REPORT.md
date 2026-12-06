# Tradely verification report

## December 6 follow-up

The work started from `148f47e26613d92cec559922b71a991f3fab2f81`. The final redesign brief replaces the earlier comparison waveform and floating opening marker with solid bars and an opening tick. Market Sync retains its separate white waveform.

| Requirement | Status | Evidence |
| --- | --- | --- |
| Timezone selector and chart header suffix removed | PASS | The replay seeds a saved timezone preference and verifies the control and suffix are absent. |
| Candle closing times and countdown | PASS | The browser verifies the local timestamp against the fixture’s UTC close and observes the countdown decrement. |
| Comparison directly below the main chart | PASS | Browser layout checks and the 1440 × 1050 Analytics capture. |
| Three cards, outer border and no normal LIVE tags | PASS | Desktop layout and computed styles show one shared border and three individually bordered cards. The normal price label contains the value and currency. |
| Positive, negative and equal movements | PASS | Chromium-family fixtures show blue, white and neutral states respectively, with a single solid fill where applicable. |
| Actual endpoints and proportional geometry | PASS | The browser measures the open marker next to either endpoint and checks fill width before and after new extremes. |
| Flat ranges and missing observations | PASS | The browser verifies neutral tracks, the available flat opening and an explicit awaiting-observations state. |
| Dynamic highs and lows | PASS | Injected Binance trades raise the high to 145 and lower the low to 124. The previous high remains 145. Browser transition events record updates to the fill, tick and label. |
| Responsive layout and different precisions | PASS | The 390 px screenshot shows stacked cards. The 320 px browser check covers USD and USDT, two and four decimals, and opening labels within both ends of the track. |
| Overlay and timeframe independence | PASS | The overlay toggles, adds the extrema to the chart and persists through a timeframe change. Comparison values stay available during the switch. |
| Synchronization at the bottom of Analytics | PASS | The browser verifies its order after the chart, comparison, technical analysis and news. |
| White synchronization wave at partial and full progress | PASS | Browser fixture renders partial and 100% completion and samples animation movement. Reduced motion and visibility lifecycle are covered. |
| Counts and expanded controls | PASS | Browser fixture checks the ready ratio and expanded retry controls. Summary and full diagnostic readiness match on the six-instrument fixture. |
| Warm chart continuity and persistent instance | PASS | Six cached switches retain one chart canvas, with zero blank time and zero remounts. |
| Crossfade, viewport and scale | PASS | Browser inspects the outgoing plot cover and tests a saved historical viewport and wheel input. |
| Dataset validation and isolation | PASS | Snapshot tests verify canonical identity and price basis. Browser tests cover delayed and failed targets and switching instruments. |
| Rapid switching | PASS | The Edge journey delivers a delayed target after a newer selection and verifies that the newer chart remains active. |
| Live candles and optional intervals | PASS | The browser exercises the live countdown, six default intervals and on-demand 1 Minute selection and removal. Backend candle tests cover revisions and finalization. |
| Binance and Yahoo integrations | PASS | The audit’s live probes returned Binance Spot daily bars and a native kline, plus Yahoo daily bars for NASDAQ and NSE. Browser regressions use local fixtures. |
| Persistent observations and transactions | PASS | The follow-up introduces no schema migration. The launcher recovery exercised a disposable, byte-identical financial sentinel. Browser regression coverage includes portfolio entry and close. |
| Windows launcher recovery locally | PASS | Fresh, missing WebSockets `RECORD`, and warm runs completed with the verifier launched under CP1252. |
| Windows launcher recovery on GitHub Actions | BLOCKED | The previous remote run reported a Unicode encoding error. The working-tree fix has local evidence and has not been tested by a new remote run. |
| Production build and frontend tests | PASS | TypeScript and Vite succeeded. Vitest passed 172 tests. |
| Backend regression tests | PASS | 375 tests passed, including startup recovery, period extrema and dataset validation. |
| Full Chromium regression | PASS | 34 browser tests passed against the production build and a disposable FastAPI and SQLite fixture. |
| Actual visual verification | PASS | Desktop, complete Analytics and mobile screenshots were inspected. The focused Microsoft Edge run passed six browser tests. |
| Performance | PASS | Warm switches, comparison updates and synchronization timings were measured. See [Performance benchmarks](CACHE_PERFORMANCE_BENCHMARKS.md). |

### Modified files

- Comparison and Analytics UI. `PriceRangeDashboard.tsx`, `AnalysisWorkspace.tsx`, `MarketSyncStatus.tsx`, `AnalysisPage.tsx`, `CandleCountdown.tsx`, `PriceChart.tsx`, `chartSeriesSync.ts`, `WaveProgress.tsx`, `WaveTrack.tsx`, and `styles/index.css`.
- Frontend market data. `analyticsSnapshotLoader.ts`, `analyticsViewStore.ts`, `candlePolling.ts`, `openComparison.ts`, and `types/api.ts`.
- Backend and recovery. `routes.py`, `candle_repository.py`, `analytics_precompute.py`, `price_ranges.py`, and `verify_startup_recovery.py`.
- Regression coverage. Browser `conftest.py`, `test_journeys.py`, `test_chart_transitions.py` and `test_market_sync_wave.py`, plus backend `test_open_comparison.py` and `test_startup_bootstrap.py`.
- Repository guidance. `POST_IMPLEMENTATION_AUDIT.md`, `OPEN_PRICE_COMPARISON.md`, `SYNC_PROGRESS_COMPONENT.md`, `CHART_TRANSITION_ARCHITECTURE.md`, `TIMEFRAME_CACHE_ARCHITECTURE.md`, `UI_COMPONENT_GUIDELINES.md`, `STARTUP_RECOVERY.md`, `CACHE_PERFORMANCE_BENCHMARKS.md`, `FINAL_VERIFICATION_REPORT.md`, `README.md`, and `CHANGELOG.md`.
- Production bundle. `frontend/dist/index.html` and the generated hashed bundles it references.

## Historical UI follow-up

The starting commit for the UI follow-up was `267a27d6fa1b34f11644f8ecb21f2a784bb322c0`, which matched the remote default branch. The live six-instrument run prepared all 36 required series without chart activity in 173.2 seconds. It stored 187,826 confirmed candles and recorded 179 Binance and 22 Yahoo requests. The previous timeframe policy would have required 84 series on that watchlist. See [measured performance](CACHE_PERFORMANCE_BENCHMARKS.md).

Schema 15 to 16 migration verification used a disposable copy of the existing database. SQLite integrity passed with zero foreign-key errors. All 24 compared tables matched across migration, including 1,084,814 current candle rows and 367,178 archived market bars. The existing running services on their default ports remained in place. The final launcher smoke tests used separate ports and a disposable database.

### Historical automated results

| Check | Result |
| --- | --- |
| Backend | 371 passed, including disposable recovery, provider gap repair, split reconciliation, watchlist scope and range tests. |
| Frontend | 172 passed. TypeScript and production generation succeeded. |
| Chromium | 30 journeys passed, including portfolio entry and close, timeframe selection, both directional fills, live comparison updates, wave animation and IndexedDB. |
| Microsoft Edge | The focused Open Price Comparison and waveform journeys passed. |
| Local launchers | Windows batch and Git Bash both skipped both installers, reached readiness on isolated ports and shut down their services. |
| Dependency and security guards | Locked Python and npm audits reported zero known vulnerabilities. Ruff, secret scanning, backup-size guard and launcher syntax checks passed. |

The browser run that overlapped the live benchmark had one transient portfolio preview timeout. The subsequent full Chromium run passed that journey with the transaction safeguards enabled. The revised checks also located and corrected a countdown badge that could overflow its plot when a live price was outside the visible price scale.

### Open Price Comparison and timeframe acceptance

| Requirement | Status | Evidence |
| --- | --- | --- |
| Main chart precedes the comparison | PASS | Chromium checks header, chart, range, sync and technical section order. |
| Daily, Weekly and Monthly immediately below the chart | PASS | Three fixed cards and a single comparison region verified at desktop and mobile widths. |
| Market Sync immediately below comparison | PASS | One region, directly following the cards in the Analytics workspace. |
| Technical Analysis follows Market Sync | PASS | Chromium layout assertion. |
| Percentage change from each period’s own open | PASS | Unit and backend tests use different native daily, weekly and monthly opens. |
| Positive figures use blue | PASS | Browser computed-style check and positive fixture. |
| Negative figures use white | PASS | Browser computed-style check and negative weekly fixture. |
| No circular current-price markers | PASS | Range track contains the fill and opening reference only. |
| Fill lies exclusively between open and current price | PASS | Browser width and unit checks in each direction. |
| Unfilled track stays dark gray | PASS | Shared stylesheet and rendered track. |
| Opening reference uses actual range position | PASS | 25% asymmetric unit fixture and DOM style inspection. |
| Actual low and high prices appear at endpoints | PASS | Browser observation checks. |
| New highs and lows rescale the track | PASS | Compatible live trade raises the visible high, with unit coverage for a new low. |
| Updates use compatible valid observations | PASS | Provider, symbol, currency, session, timestamp and basis checks. Tests reject stale and out-of-order inputs. |
| Compact animated white waveform | PASS | Chromium verifies white path, dark track, active animation and collapsed height. |
| Wave length represents actual completion | PASS | Two of six ready is 33.33%. Rate-limited and failed fixtures preserve that ratio. |
| Completion produces a stationary full-width white line | PASS | Browser checks 100%, stationary animation state and visible straight line. |
| Synchronization details remain expandable | PASS | Browser opens the custom disclosure and finds failed-series retry. |
| Exactly 1H, 2H, 4H, 1D, 1W and 1M by default | PASS | Browser checks the exact ordered toolbar and 1D selection. |
| Only compatible defaults are mandatory | PASS | Queue, migration and real six-instrument startup verify 36 required series. |
| Extras are accessible in Add Interval | PASS | Browser uses keyboard and pointer on the custom listbox. |
| Optional intervals are retrieved on demand | PASS | Browser selects and removes 1m and restores the preference after reload. Queue tests exclude optional jobs from startup. |
| Existing historical observations are preserved | PASS | Schema migration and optional queue migration tests. |
| Live candles and countdowns continue | PASS | Native live Binance probe, candle finalization and volume tests, chart countdown and timezone browser check. |
| Application controls use custom styling | PASS | Source audit and Chromium checks cover selects, date inputs, forms, scrollbars and dialogs. |
| Financial data and confirmations remain intact | PASS | Disposable migration and portfolio form journeys. |
| Existing and new local regression tests | PASS | See the current automated results below. |

### Startup recovery acceptance

| Requirement | Status | Evidence |
| --- | --- | --- |
| Healthy `run.bat` | PASS | Both services reached readiness and shut down cleanly in a disposable Windows smoke run. |
| `run.bat` recovers missing WebSockets metadata | PASS | Real damaged `.venv` was preserved. A second real install recovered missing `RECORD` in a disposable checkout. |
| Equivalent `run.sh` recovery | PASS | Fresh, damaged and warm launcher stages passed under Git Bash on Windows. |
| Package hashes stay enforced | PASS | Complete hashed Python install, rollback fixture for hash errors, and npm lock integrity. |
| Existing financial records preserved | PASS | Disposable database verification and byte-identical financial sentinel through launcher recovery. |
| Healthy repeat launches skip both installs | PASS | Both launchers logged two installation skips. |
| Binance and Yahoo continue working | PASS | BTCUSDT daily REST and public WebSocket, plus NASDAQ and NSE daily probes and mixed live watchlist. |
| Automatic watchlist synchronization | PASS | Live startup finished with the UI closed. |
| Persistent candle caching | PASS | SQLite persisted 187,826 candles and repeated fixture reads made zero provider requests. |
| Gap tracking and repair | PASS | Tests cover incomplete retries, confirmed repair, holiday exclusion and expired retention. |
| Corporate-action limitation | PASS | Split fixtures verify daily reconstruction and isolation of unrecoverable intraday data across native and derived series. |
| Live candles and countdowns | PASS | Provider stream, cumulative volume and forming state remain tested. |
| Daily, monthly and yearly range calculations | PASS | Legacy range API remains tested. The replacement dashboard follows the newer daily, weekly and monthly specification. |
| Existing automated tests | PASS | See current automated results. |
| New startup regressions | PASS | 22 parametrized startup cases plus disposable launcher scenarios. |
| Cross-platform CI on this revision | BLOCKED | The new matrix is committed in the preceding recovery work. Current UI and provider changes were verified locally on Windows. The earlier six-job workflow run is available at [GitHub Actions](https://github.com/Ralware/Tradely/actions/runs/47627471885). |

### Changed files

This inventory compares the combined recovery and UI work against the provider migration commit `e0cf2bf`. It includes the production assets replaced by the rebuild.

**Startup, CI and release**

- `.github/workflows/ci.yml`
- `.gitignore`
- `CHANGELOG.md`
- `README.md`
- `run.bat`
- `run.sh`
- `scripts/benchmark_market_startup.py`
- `scripts/bootstrap_environment.py`
- `scripts/start_tradely.py`
- `scripts/verify_startup_recovery.py`

**Backend**

- `backend/app/api/routes.py`
- `backend/app/backup/classification.py`
- `backend/app/core/candle_repository.py`
- `backend/app/core/database.py`
- `backend/app/core/timeframes.py`
- `backend/app/main.py`
- `backend/app/providers/binance.py`
- `backend/app/providers/yahoo_finance.py`
- `backend/app/services/analytics_precompute.py`
- `backend/app/services/market.py`
- `backend/app/services/market_stream.py`
- `backend/app/services/price_ranges.py`
- `backend/app/services/quotes.py`
- `backend/tests/test_market_overhaul.py`
- `backend/tests/test_open_comparison.py`
- `backend/tests/test_startup_bootstrap.py`

**Frontend source and browser fixtures**

- `frontend/package.json`
- `frontend/src/components/analysis/AnalysisWorkspace.tsx`
- `frontend/src/components/analysis/MarketSyncStatus.tsx`
- `frontend/src/components/analysis/PriceRangeDashboard.test.ts`
- `frontend/src/components/analysis/PriceRangeDashboard.tsx`
- `frontend/src/components/analysis/TimeframeSelector.tsx`
- `frontend/src/components/charts/AddIntervalPopover.tsx`
- `frontend/src/components/charts/CandleCountdown.tsx`
- `frontend/src/components/common/Badge.tsx`
- `frontend/src/components/common/Select.tsx`
- `frontend/src/components/portfolio/TransactionForm.tsx`
- `frontend/src/components/ui/WaveProgress.tsx`
- `frontend/src/contexts/SelectedInstrumentContext.tsx`
- `frontend/src/pages/BacktestingPage.tsx`
- `frontend/src/services/analyticsSnapshotLoader.test.ts`
- `frontend/src/services/analyticsSnapshotLoader.ts`
- `frontend/src/services/candlePolling.ts`
- `frontend/src/services/datasetIdentity.ts`
- `frontend/src/services/marketService.ts`
- `frontend/src/services/snapshotDatabase.ts`
- `frontend/src/services/snapshotHydrator.test.ts`
- `frontend/src/services/snapshotHydrator.ts`
- `frontend/src/services/snapshotStore.test.ts`
- `frontend/src/services/snapshotStore.ts`
- `frontend/src/styles/index.css`
- `frontend/src/types/api.ts`
- `frontend/src/utils/timeframes.ts`
- `frontend/tests/browser/test_journeys.py`
- `frontend/tests/browser/test_market_sync_wave.py`
- `frontend/tests/browser/test_snapshot_storage.py`
- `frontend/vite.config.ts`

**Documentation**

- `docs/CACHE_AUDIT_REPORT.md`
- `docs/CACHE_PERFORMANCE_BENCHMARKS.md`
- `docs/DEPENDENCY_MANAGEMENT.md`
- `docs/FINAL_VERIFICATION_REPORT.md`
- `docs/OPEN_PRICE_COMPARISON.md`
- `docs/POST_IMPLEMENTATION_AUDIT.md`
- `docs/PROVIDER_CAPABILITIES.md`
- `docs/STARTUP_RECOVERY.md`
- `docs/SYNC_PROGRESS_COMPONENT.md`
- `docs/TIMEFRAME_CACHE_ARCHITECTURE.md`
- `docs/UI_COMPONENT_GUIDELINES.md`
- `docs/WATCHLIST_SYNCHRONIZATION.md`

**Generated production assets**

- `frontend/dist/assets/AnalysisPage-DIHgTMX6.js`
- `frontend/dist/assets/AnalysisPage-DRDaFkR5.js`
- `frontend/dist/assets/BacktestingPage-DN2U5w9E.js`
- `frontend/dist/assets/BacktestingPage-gYh9gPF_.js`
- `frontend/dist/assets/Dialog-Bp4dn9-g.js`
- `frontend/dist/assets/Dialog-CPDvdxrm.js`
- `frontend/dist/assets/Field-BMK8AdWi.js`
- `frontend/dist/assets/Field-DZdfwZTc.js`
- `frontend/dist/assets/NewsPage-Da2Op-h6.js`
- `frontend/dist/assets/NewsPage-nHwiJjay.js`
- `frontend/dist/assets/PortfolioPage-BLyzGSMI.js`
- `frontend/dist/assets/PortfolioPage-CTibMwPG.js`
- `frontend/dist/assets/Select-CrTdidZC.js`
- `frontend/dist/assets/Select-DlBZLh9G.js`
- `frontend/dist/assets/index-BKTVLAHM.js`
- `frontend/dist/assets/index-D7kiGn6Z.css`
- `frontend/dist/assets/index-DWksZgfY.js`
- `frontend/dist/assets/index-Dv182Nm6.css`
- `frontend/dist/assets/newsService-BTEO5yVH.js`
- `frontend/dist/assets/newsService-BpGJQcFo.js`
- `frontend/dist/index.html`

The remainder of this report records the earlier provider-migration baseline.

## Summary

Tradely uses Binance Spot for crypto and Yahoo Finance for equities, retains completed OHLCV in SQLite, and schedules watchlist synchronization independently of browser activity. The chart shows provider-derived forming candles, closing boundaries and daily, monthly and annual ranges. Normal startup and shutdown no longer require the Node bridge.

The live integration, migration and Windows checks support the outcomes below. Cross-platform CI and several detailed acceptance cases remain open. The working SQLite database was left in place. Migration verification used a disposable copy of its verified backup.

## Baseline and implementation

GitHub main and the starting working tree matched commit `383f5e9262dbc28f50e8ecae5c54fb31667770a9`. Windows baseline testing recorded 324 backend tests and 168 frontend tests. Original defects included range-keyed volatile history, an unconditional backtest provider bypass, a second copy of candles maintained by analytics, provider identity omissions in snapshot keys, bridge-dependent startup and no period range or close countdown. The [audit](COMPLETE_SYSTEM_AUDIT.md) maps the original findings to the changes and validation.

## Real market data

| Check | Observed result |
| --- | --- |
| Binance Spot REST | BTCUSDT, ETHUSDT and SOLUSDT each supplied eight daily observations including the open UTC day. All three supplied timestamped aggregate trades and Spot price, lot and notional filters. |
| Yahoo Finance NSE | RELIANCE.NS, TCS.NS and INFY.NS each supplied seven daily observations and a timestamped INR quote. |
| Yahoo Finance BSE | RELIANCE.BO supplied seven daily observations and a timestamped INR quote. |
| Yahoo Finance international | AAPL, MSFT and NVDA each supplied six daily observations and a timestamped USD quote. SHEL.L supplied seven daily observations and a GBP quote after pence normalization. |
| Provider HTTP counts | The separate listing probe measured 13 Binance and 17 Yahoo requests with zero errors. These are HTTP adapter counters. |
| Live native subscriptions | The public Binance socket emitted one-minute observations for all three crypto fixtures. A separate BTCUSDT run observed two forming intervals, accepted a final event and persisted exactly one completed row. |
| Closing equity session | The quote probe ran on a Sunday. The latest verified equity quote timestamps were from Friday, 4 December 2026. Open-session Yahoo progression was exercised with fixtures. |
| Live startup | A disposable two-instrument watchlist containing BTCUSDT and AAPL prepared all 28 supported series in 272.3 seconds without chart activity. It stored 363,953 completed candles, processed 2,025 kline events, and measured 333 Binance and 11 Yahoo HTTP requests. The database file occupied 115,376,128 bytes at that point. No series errors remained. |

## Data integrity and security

Schema 14 migration on a copy of the local v13 backup preserved financial and archived market rows. SQLite quick check and foreign key checks passed. Transaction, preference and quote data hashes matched before and after the migration. The second initialization was idempotent. Backup and restore regression tests also ran with disposable data. See [database migration](DATABASE_MIGRATION_REPORT.md).

The local access tests, repository secret guard, backup-size guard, Python and npm dependency audits, and launcher syntax check were run. The Python and npm audits reported zero known vulnerabilities. Existing strategy and transaction cost defaults remain in use. The ledger continues to account in native currencies. Binance verified trades may serve as live references. Yahoo regular-session marks are delayed valuations. Manually recorded prices carry their own source and signed preview. See [security and integrity](SECURITY_AND_DATA_INTEGRITY.md).

## Automated results

The verification totals and remaining environmental checks are summarized below. See [measured cache performance](CACHE_PERFORMANCE_BENCHMARKS.md) for the controlled baseline and revised cache comparison.

| Check | Result |
| --- | --- |
| Backend tests on Windows | 341 passed, including provider fixtures, SQLite reuse, startup, migrations, backups, ledger safeguards and backtest reuse. |
| Frontend unit tests | 168 passed across 26 files. |
| Browser journeys in Chromium | 29 passed, including countdown, overlays, timeframe selection, portfolio SSE and backup restore. |
| TypeScript and Vite production build | Passed. The generated frontend is included in the working tree. |
| Ruff, launcher syntax, secret guard, backup guard, lock export | Passed. The guards also checked the changed files through a temporary Git index. |
| Python and npm dependency audits | Zero known vulnerabilities reported. |

The suite emitted NumPy timedelta deprecation warnings. The Windows test host verified the original moving-average constituent regression and the added floating-point tie case. The reported macOS failure remains unverified after this fix. The matrix records 44 PASS, 2 FAIL and 1 BLOCKED.

## Acceptance matrix

| Requirement | Status | Evidence or remaining work |
| --- | --- | --- |
| Binance cryptocurrency provider | PASS | Live BTCUSDT, ETHUSDT and SOLUSDT REST, trade timestamps, filters and streams. Deterministic pagination and rate limit tests. |
| Yahoo Finance Indian stocks | PASS | Live RELIANCE.NS, TCS.NS, INFY.NS and RELIANCE.BO histories and quotes. |
| Yahoo Finance international stocks | PASS | Live AAPL, MSFT, NVDA and SHEL.L histories and quotes, including GBP conversion. |
| Correct instrument discovery | PASS | Exact listing resolution tests and Chromium watchlist search journeys. |
| Provider-aware symbol resolution | PASS | Exchange qualification tests, provider response validation and exact pair verification. |
| No active TradingView dependency | PASS | Normal startup uses the public provider registry. The browser application ran against FastAPI without the archived bridge. |
| Automatic startup synchronization | PASS | The startup queue initiated the live run independently of browser navigation. |
| Entire watchlist synchronization | PASS | Live smoke prepared both entries from the isolated watchlist. |
| All supported timeframe synchronization | PASS | Live smoke reached 28 of 28 series. |
| Persistent historical OHLCV | PASS | SQLite repository tests and 363,953 completed rows in the live startup database. |
| Restart-safe candle storage | PASS | New MarketService instance read the same range with zero HTTP transport calls. |
| Range-aware historical retrieval | PASS | 30-day and 90-day overlap reused storage. Extension fetched only the uncovered part. |
| Incremental synchronization | PASS | Correction and range-tail tests. Native Binance close and next-bar progression were observed live. |
| Continuous unselected instrument updates | PASS | The backend-only startup and multiplexed socket runs processed events with no chart open. |
| Durable job recovery | PASS | Concurrent claims and expired-lease recovery tests in the durable SQLite queue. |
| Synchronization dashboard | PASS | Chromium loads the market sync component and the live smoke validates reported queue and series counts. |
| Independent timeframe caches | PASS | Canonical series include interval, provider and adjustment. Live readiness counted all 28 identities separately. |
| Correct derived equity timeframes | PASS | Live NSE 2h and live AAPL derivations. Fixtures cover NYSE early closure and missing source observations. |
| Instant warm-cache navigation | PASS | Median warm Chromium navigation was 84.8 ms across six switches between the same preloaded daily and hourly fixture charts. |
| Live forming candles | PASS | Live Binance open bars, interval change and Chromium countdown journey. |
| Accurate OHLCV progression | PASS | Deterministic cumulative-volume and out-of-order tests. The live fixture accepted actual provider observations. |
| Candle-close countdown | PASS | Chromium checks that the displayed number changes as wall time advances. |
| Exact expected closing time | PASS | Binance close millisecond normalization and equity early-close test. Chromium checks timezone selection. |
| Automatic candle finalization | PASS | Live `x=true` kline persisted once. Duplicate finality test confirms idempotency. |
| Automatic next-candle progression | PASS | The separate live stream run observed the next forming interval. |
| Correct market closure handling | PASS | Session calendar and shortened-bar tests, plus the successful Sunday startup after skipping closure-only retrieval windows. |
| Delayed-data status | PASS | Yahoo fixture and timestamped weekend live quotes, labeled delayed. |
| Daily price-range dashboard | PASS | Controlled daily extrema and forming-bar range tests, plus browser rendering. |
| Monthly price-range dashboard | PASS | Month-to-date business logic and separate chart-independent period selection. |
| Yearly / 52-week price-range dashboard | PASS | Controlled 52-week extrema and Chromium year-to-date selection across timeframe change. |
| Current price range marker | PASS | Proportional position from the range engine and graphical clamping in the rendered card. |
| Absolute high/low distances | PASS | Fixture validates explicit low and high distance definitions. |
| Percentage high/low distances | PASS | Fixture checks high distance versus the move from current price. Flat and outside ranges are covered. |
| Live range updates | PASS | The ranges fixture verifies a forming daily candle moves the relevant extrema and the following calculation reuses cached confirmed extrema. |
| Optional range overlays | PASS | Chromium exercised the selected high and low overlay and verified that the chart rendering changed. |
| Corporate-action correctness | FAIL | Split, dividend, total-return isolation and pence conversion have fixture coverage. The daily repricing test verifies that a revised split replaces cached prices without applying the adjustment twice. Older intraday observations outside Yahoo's window need explicit reconciliation because that history cannot be fetched again. |
| Confirmed and provisional analytics separation | PASS | A separate local endpoint and expandable UI calculate an explicitly provisional rating. The fixture verifies zero new HTTP calls and preserves the confirmed dataset count and revision. |
| Historical backtest candle reuse | PASS | Backtest integration with a measured HTTP mock verifies zero requests on reuse and parameter-only changes. |
| Backtest reproducibility | PASS | Dataset fingerprint, price basis, finality and evaluation range key the calculation. Fixed historical run and cache-hit fixture. |
| Portfolio data integrity | PASS | Ledger data preserved by the database migration and FIFO, hedge and fee regression tests exercised. |
| Transaction safeguards | PASS | Signed confirmation, idempotency and rollback tests, including manual price tamper rejection. |
| Backup and recovery | PASS | Verified v13 backup, idempotent v14 migration and browser backup, dry run and restore regression. |
| Cross-platform CI | BLOCKED | This environment is Windows. Linux and macOS hosted jobs require running the changed revision in GitHub Actions. Access to the reported run returned HTTP 403. |
| Frontend and browser tests | PASS | Local TypeScript, Vitest, production build and Chromium results listed above. |
| Security verification | PASS | Existing access and safeguard tests, dependency audits, secret guard and tracked backup guard. |
| Actual performance benchmarks | FAIL | Controlled cache request and latency comparisons and live startup measurements are recorded. Browser and repeated-backtest timings are recorded. Equivalent market startup, detailed live rendering, range latency and memory benchmarks remain open. |
| Updated documentation | PASS | README, changelog, environment template and all 13 requested technical reports are present. |

## Other open checks

Individual provider limitations can include stale observations, request throttling, listing changes and limited repair history. Gap fixtures verify missing observations and closure-only windows. Exhaustive provider gap coverage and some requested intermediate job states remain open. The history extension control persists a larger range target while the shared queue reuses coverage. The startup smoke used an isolated watchlist. It does not measure cold startup for every instrument in the owner's database.

## Working tree inventory

The generated frontend build replaces obsolete hashed assets. The two separately modified archived bridge files, `tradingview-bridge/live-quotes.mjs` and `tradingview-bridge/live-quotes.test.mjs`, were left outside this change inventory.

### Created files

- `backend/app/core/candle_repository.py`
- `backend/app/core/timeframes.py`
- `backend/app/providers/binance.py`
- `backend/app/providers/yahoo_finance.py`
- `backend/app/services/aggregation.py`
- `backend/app/services/market_stream.py`
- `backend/app/services/price_ranges.py`
- `backend/tests/test_market_overhaul.py`
- `docs/CACHE_AUDIT_REPORT.md`
- `docs/CACHE_PERFORMANCE_BENCHMARKS.md`
- `docs/CANDLE_COUNTDOWN_SPECIFICATION.md`
- `docs/COMPLETE_SYSTEM_AUDIT.md`
- `docs/DATABASE_MIGRATION_REPORT.md`
- `docs/FINAL_VERIFICATION_REPORT.md`
- `docs/LIVE_CANDLE_ARCHITECTURE.md`
- `docs/MARKET_DATA_PROVIDER_MIGRATION.md`
- `docs/PRICE_RANGE_DASHBOARD.md`
- `docs/PROVIDER_CAPABILITIES.md`
- `docs/SECURITY_AND_DATA_INTEGRITY.md`
- `docs/TIMEFRAME_CACHE_ARCHITECTURE.md`
- `docs/WATCHLIST_SYNCHRONIZATION.md`
- `frontend/dist/assets/AnalysisPage-DRDaFkR5.js`
- `frontend/dist/assets/BacktestingPage-gYh9gPF_.js`
- `frontend/dist/assets/Dialog-CPDvdxrm.js`
- `frontend/dist/assets/Field-BMK8AdWi.js`
- `frontend/dist/assets/NewsPage-Da2Op-h6.js`
- `frontend/dist/assets/PortfolioPage-BLyzGSMI.js`
- `frontend/dist/assets/Select-DlBZLh9G.js`
- `frontend/dist/assets/index-BKTVLAHM.js`
- `frontend/dist/assets/index-D7kiGn6Z.css`
- `frontend/dist/assets/newsService-BTEO5yVH.js`
- `frontend/src/components/analysis/MarketSyncStatus.tsx`
- `frontend/src/components/analysis/PriceRangeDashboard.tsx`
- `frontend/src/components/analysis/ProvisionalRating.tsx`
- `frontend/src/components/charts/CandleCountdown.tsx`

### Modified files

- `.env.example`
- `.github/workflows/ci.yml`
- `CHANGELOG.md`
- `README.md`
- `backend/app/api/routes.py`
- `backend/app/backup/classification.py`
- `backend/app/core/config.py`
- `backend/app/core/database.py`
- `backend/app/core/instruments.py`
- `backend/app/core/models.py`
- `backend/app/core/sessions.py`
- `backend/app/core/trading_rules.py`
- `backend/app/instruments/capabilities.py`
- `backend/app/instruments/catalogue.py`
- `backend/app/instruments/catalogue_data.py`
- `backend/app/instruments/models.py`
- `backend/app/instruments/provider_mapping.py`
- `backend/app/instruments/resolver.py`
- `backend/app/instruments/search.py`
- `backend/app/main.py`
- `backend/app/providers/base.py`
- `backend/app/providers/tradingview.py`
- `backend/app/services/analytics_precompute.py`
- `backend/app/services/backtest.py`
- `backend/app/services/freshness.py`
- `backend/app/services/market.py`
- `backend/app/services/portfolio.py`
- `backend/app/services/quotes.py`
- `backend/app/services/transaction_confirmation.py`
- `backend/app/services/tv_technical_rating.py`
- `backend/tests/test_analytics_precompute.py`
- `backend/tests/test_api.py`
- `backend/tests/test_instruments.py`
- `backend/tests/test_portfolio_api.py`
- `backend/tests/test_providers.py`
- `backend/tests/test_quotes.py`
- `frontend/dist/index.html`
- `frontend/src/App.tsx`
- `frontend/src/components/analysis/AnalysisWorkspace.tsx`
- `frontend/src/components/charts/PriceChart.tsx`
- `frontend/src/components/charts/candleReconcile.ts`
- `frontend/src/components/charts/chartSeriesSync.ts`
- `frontend/src/components/portfolio/ClosePositionDialog.tsx`
- `frontend/src/components/portfolio/TransactionForm.tsx`
- `frontend/src/services/analyticsSnapshotLoader.test.ts`
- `frontend/src/services/analyticsSnapshotLoader.ts`
- `frontend/src/services/candlePolling.ts`
- `frontend/src/services/marketService.ts`
- `frontend/src/services/snapshotDatabase.ts`
- `frontend/src/services/snapshotHydrator.test.ts`
- `frontend/src/types/api.ts`
- `frontend/src/utils/precision.ts`
- `frontend/src/utils/quoteQuality.ts`
- `frontend/src/utils/timeframes.test.ts`
- `frontend/src/utils/timeframes.ts`
- `frontend/tests/browser/conftest.py`
- `frontend/tests/browser/test_journeys.py`
- `frontend/tests/browser/test_snapshot_storage.py`
- `pyproject.toml`
- `requirements.txt`
- `run.bat`
- `run.sh`
- `uv.lock`

### Removed files

- `frontend/dist/assets/AnalysisPage-DGKxhiI1.js`
- `frontend/dist/assets/BacktestingPage-BSbqrqMF.js`
- `frontend/dist/assets/Dialog-BIVEnrPC.js`
- `frontend/dist/assets/Field-C_4byUr0.js`
- `frontend/dist/assets/NewsPage-Chit5aqd.js`
- `frontend/dist/assets/PortfolioPage-gpvD9mNn.js`
- `frontend/dist/assets/Select-Ddn_HxN0.js`
- `frontend/dist/assets/index-BmxlPZi-.js`
- `frontend/dist/assets/index-DKgNA-Z7.css`
- `frontend/dist/assets/newsService-BTAyXHUL.js`
