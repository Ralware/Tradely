# Backtesting engineering report

The overhaul is in the working tree on `main`. The upstream head at the start of the audit was `edae99fe6372470970f16c3f1ef4d1439af2153e`, which matched the commit in the previous audit. Development and live provider probes used disposable databases. The existing generated frontend was copied to `.work/backtest-preserved-dist` before the repository's production build was regenerated.

## Audit findings and resolutions

| Finding | Severity and root cause | Resolution and primary files | Verification |
| --- | --- | --- | --- |
| A. 230 completed bars could pass coverage and fail simulation | High. The undated engine added an independent 240-bar floor. | The registry computes dynamic signal warm-up. Coverage, preflight and simulation require the configured prefix and a following execution observation. `registry.py`, `coverage.py`, `history.py`, `backtest.py` | The 230-bar API fixture completed with 220 warm-up bars and ten daily evaluation bars. |
| B. Exploratory accepted missing volume that indicators refused | High. Coverage and indicators applied different volume policies. | Relative volume is required with the default strategy. An explicit configuration switch disables the volume filter and its lookback requirement. `registry.py`, `strategy_config.py`, `indicators.py` | Both data-quality modes reject required missing volume. The disabled-filter fixture succeeds with missing volume. |
| C. An all-zero volume series silently produced zero trades | High. An all-zero prior volume mean makes the relative value undefined. | Missing, zero and invalid volume have distinct handling. Undefined volume is counted in signal diagnostics and a wholly unevaluable window is refused. `registry.py`, `backtest.py` | Zero-volume rejection and explicit filter disablement pass in both data-quality modes. |
| D. Venue gap could make a position impossible to close | Critical. Exit validation raised a generic fill error without position accounting. | Incomplete execution reports preserve the position, event timestamp, realized equity and reference marked equity. The job publishes failure diagnostics. `execution.py`, `backtest.py`, `backtesting.py` | Static and dated-rule fixtures confirm the unfilled gap exit and an off-tick final exit. |
| E. Comparison could conflate different effective evaluation windows | High. Identity used the loaded frame and request assumptions without requiring equal effective dates. | The comparison records effective dates, evaluation prices and observation timing, execution assumptions and engine identity. Studies share a training evaluation start after the longest warm-up. `backtesting.py`, `validation.py`, `BacktestResults.tsx` | Different undated SMA lookbacks fail equivalence. The same lookbacks compare over a fixed requested evaluation window. |
| F. A recently closed Yahoo candle could be counted as missing | High. Coverage counted scheduled closes while ingestion waited for publication. | Ingestion, coverage and backtesting use the provider publication buffer and any later recorded provider observation time. Signal and fill timestamps are separate. `candle_finality.py`, `market.py`, `coverage.py`, `backtest.py` | The recent-close fixture reports zero missing bars. The delayed-signal fixture fills at its first eligible later open. |
| G. Retention settings and local history conflicted | High. Rolling provider retention and configured fetch horizons were treated as the same window. | One provider boundary is used by the adapter and SQLite service. Dated history can use verified older rows. Preflight exposes retention and known local availability. `timeframes.py`, `yahoo_finance.py`, `market.py`, `history.py` | Strict 1H equity backtest used retained candles outside Yahoo retention with zero provider calls. |
| Missing candles required a separate repair workflow | High. Durable repair records were processed only during refresh work. | The backtest request runs bounded repairs on eligible missing ranges and revalidates the result. Repairs preserve retry limits and mark expired requests unavailable. `market.py`, `candle_repository.py` | A cold fixture discovered a gap and fetched only the missing window on its repair pass. |
| Indian calendars relied entirely on an exchange proxy | High. NSE exceptional cash sessions had incomplete coverage. | The session service incorporates published 2026 closures and models the ambiguous Muhurat interval conservatively. Strict policy retains the estimated-calendar refusal. `sessions.py`, `candle_finality.py`, `coverage.py` | Fixture browser run refused strict NSE and completed explicit exploratory NSE. A live exploratory RELIANCE daily run completed. |
| Results tied up the request and could be mistaken for a failed new run | High. The workspace used one synchronous request and browser aborts. | The local job queue adds progress, coalescing, bounded concurrency and cooperative cancellation. Result metadata stays attached to the completed archive. `jobs.py`, `backtesting.py`, `useBacktestJob.ts` | Queue and running cancellation pass. Browser reload restored a running 1H job and cancelled it. |
| Full ledgers and equity series inflated the interactive response | Medium. The original path sent every equity mark and trade to the browser. | Jobs return sampled visualization points and compact statistics. The ledger has server paging, filters, sort, CSV and exact saved candles around selected observations. `experiments.py`, `backtesting.py`, `ExperimentTrades.tsx`, `ExperimentPriceChart.tsx` | 1,000 to 100,000 observation benchmarks and the browser saved-price journey. |
| Research discovery depended on browser storage | Medium. Only the browser knew which manifests to reopen. | The local archive index supports browsing, annotation, filtering and export. Archive removal preserves a recoverable manifest. `experiments.py`, `recovery.py`, `ExperimentLibrary.tsx` | Archive lookup, notes, filtering, export and exact replay are exercised against disposable storage. |
| Parameter studies had a runner and checkpoint ledger with no workspace entry point | High. The runner was callable only through Python. | The workspace queues deterministic explicit, grid and seeded sample plans from strict saved datasets. Training metrics, fold settings, trial budgets and final holdout are declared in advance. `study_requests.py`, `studies.py`, `validation.py`, `ResearchStudy.tsx` | Offline checkpoint recovery and browser walk-forward with an explicit untouched-by-selection holdout. |

Sources for Indian calendar policy are recorded in the [backtesting methodology](../BACKTESTING_METHODOLOGY.md).

## Architecture

```mermaid
flowchart LR
    A[Instrument and registry-backed draft] --> B[History and capability preflight]
    B --> C[Bounded local research queue]
    C --> D[SQLite candles and provenance]
    D <--> E[Provider windows and bounded gap repair]
    D --> F[Session, finality and coverage validation]
    F --> G[Causal indicator and signal arrays]
    G --> H[Orders, protection and equity marks]
    H --> I[Metrics and reconciliation]
    H --> J[Incomplete execution diagnostics]
    I --> K[Immutable experiment and dataset archive]
    K --> L[Summary, ledger, saved price chart and export]
    K --> M[Training, validation and final holdout]
    M --> N[Verified study checkpoints]
    N --> L
```

## Financial correctness

Completed results reconcile starting capital plus realized net P&L to final equity, gross P&L minus modeled costs to net P&L, and the final equity mark to finalized account equity. The checks use `1e-8` absolute and `1e-10` relative tolerances. Fees and slippage reconcile independently. Equity accounting uses the full evaluation sequence. Only visualization data is sampled.

In the shortened-session fixture, 1,000 initial capital and 0.5% risk give a risk budget of 5. A long entry at 100 and protection at 98 with 10 combined bps per side risk 2.198 per unit. Normalized sizing is approximately 2.2747952684 units. Gross loss is approximately 4.5495905369 and modeled costs are approximately 0.4504094631. Net loss is 5 and realized R is −1. Separate fixtures cover short exposure, pending market exits, gaps, protective activation, tick and lot limits, rule changes and equity reconciliation.

The failed venue gap fixture preserves two units and 1,000 realized equity. An 80 opening reference yields a 960 mark with zero costs. No finalized trade or performance archive is produced for that failure. Intrabar stops retain earliest and latest execution times.

## Workspace and research

The pitch-black workspace exposes UTC ranges, preflight and active job stages. The equity, benchmark and drawdown charts share a viewport and crosshair. Trades support filtering, selection, CSV and exact saved price observations. Completed runs and mutable research notes use disk storage. The source dataset, strategy revision and execution assumptions remain bound to the experiment.

Trend + Donchian has independent A, B and C drafts on 1D, 4H and 1H. The other supported intervals remain available for single simulations. Studies support expanding and rolling training, fixed validation windows, training-only ranking criteria, an explicit final holdout, minimum trade counts and bounded, resumable trials. Reports keep cross-instrument currencies and outcomes separate. The default variants remain unqualified research candidates.

## Live provider probes

All four application probes used a disposable database and evaluation dates from 2026-09-15 through 2026-10-30 UTC. Times include local storage and archive writes for these individual requests.

| Listing | Interval and policy | Confirmed input bars | Effective bars | Completed trades | Elapsed |
| --- | --- | ---: | ---: | ---: | ---: |
| Binance Spot BTCUSDT | 1H strict | 1,324 | 1,104 | 4 | 1.90 s |
| Binance Spot BTCUSDT | 4H strict | 496 | 276 | 2 | 0.47 s |
| Nasdaq AAPL | 1D strict | 254 | 34 | 0 | 2.03 s |
| NSE RELIANCE | 1D exploratory | 252 | 32 | 0 | 1.69 s |

The separate live spot and global equity provider contract probes also passed. The futures probe was outside this backtest verification.

## Verification results

| Check | Result |
| --- | --- |
| Backend Ruff and mypy | Passed |
| Backend pytest | 533 passed, 0 failed, 0 skipped |
| Frontend ESLint and TypeScript | Passed |
| Frontend Vitest | 240 passed across 41 files |
| Production frontend build | Passed |
| Browser pytest | 78 passed, 0 failed, 7 skipped |
| Opt-in provider contracts | 2 passed, 1 deselected |
| Existing local compatibility | Read-only candle schema check and 200 observation boundaries passed. All nine existing experiment manifests opened and passed their applicable integrity checks. |

The browser suite covered configuration, cancellation after navigation, date selection, studies, comparison, reopening, reproduction and the other workspaces. Desktop and mobile captures at 1,366 and 390 pixels were inspected. The seven skipped browser cases require a configured real-data Tradely server and cover existing Analytics and SuperView workflows. Test fixtures and smoke checks left the user's live database and saved files in place.

## Performance

The [performance report](../PERFORMANCE_BENCHMARKS.md#backtest-pipeline-baseline-and-release) records median and P95 at 1,000, 5,000, 10,000, 25,000, 50,000 and 100,000 candles. The [raw measurements](BACKTESTING_BENCHMARKS.json) retain stage timings, payload sizes, archive sizes, working-set high water marks and browser main-thread results. The fixture profiles isolate local work from provider latency. Cold runs and complete archive writes can cost more because the engine includes additional timing, benchmark and diagnostic fields. Warm exact-result reuse and compact browser rendering account for the measured improvements.

## Limits of verification

- Complete point-in-time NSE session and auction-eligibility histories remain an external dependency. The strict policy refuses estimated periods. A normal 09:15–15:30 session yields one full 4H signal observation and a 2h15m execution-only observation. Strict eligibility still requires a verified calendar.
- Maximum available uses the configured provider request horizon and any older verified retained history. Exact listing history depends on upstream evidence. Historical revisions and corporate-action availability still depend on the provider.
- Historical Yahoo publication uses a conservative modeled delay. Event timestamps are exact where persisted. Intrabar stop fills are conservative estimates derived from OHLC observations.
- Studies inherit recorded normalized execution assumptions. Venue-constrained parameter studies and pooled multicurrency portfolios are outside the delivered local study runner.
- Saved charts use bounded visualization windows. The full experiment and underlying observations remain available for export. Older experiments can be reopened, while exact reproduction requires a compatible engine and input archive.

## File inventory

The list covers source work from this overhaul. Several files already contained working-tree changes. The generated build includes the source present in this checkout.

### Added source, verification and benchmark files

- `backend/app/research/history.py`
- `backend/app/research/jobs.py`
- `backend/app/research/study_requests.py`
- `backend/tests/test_backtest_workflow.py`
- `frontend/src/components/backtesting/BacktestResults.tsx`
- `frontend/src/components/backtesting/ExperimentLibrary.tsx`
- `frontend/src/components/backtesting/ExperimentPriceChart.tsx`
- `frontend/src/components/backtesting/ExperimentStatistics.tsx`
- `frontend/src/components/backtesting/ExperimentTrades.tsx`
- `frontend/src/components/backtesting/HistoryFields.tsx`
- `frontend/src/components/backtesting/ResearchStudy.tsx`
- `frontend/src/components/backtesting/StrategyPresets.tsx`
- `frontend/src/hooks/useBacktestJob.ts`
- `frontend/tests/browser/test_backtest_research.py`
- `scripts/benchmark_backtest_pipeline.py`
- `scripts/benchmark_backtest_browser.py`
- `docs/verification/BACKTESTING_OVERHAUL.md`
- `docs/verification/BACKTESTING_BENCHMARKS.json`

### Modified source and documentation

- `README.md`
- `backend/app/api/backtesting.py`
- `backend/app/core/candle_finality.py`
- `backend/app/core/candle_repository.py`
- `backend/app/core/models.py`
- `backend/app/core/sessions.py`
- `backend/app/core/timeframes.py`
- `backend/app/main.py`
- `backend/app/providers/binance.py`
- `backend/app/providers/yahoo_finance.py`
- `backend/app/research/coverage.py`
- `backend/app/research/experiments.py`
- `backend/app/research/recovery.py`
- `backend/app/research/registry.py`
- `backend/app/research/studies.py`
- `backend/app/research/validation.py`
- `backend/app/services/backtest.py`
- `backend/app/services/execution.py`
- `backend/app/services/indicators.py`
- `backend/app/services/market.py`
- `backend/app/services/observations.py`
- `backend/app/services/performance_metrics.py`
- `backend/app/services/strategy_config.py`
- `backend/app/services/technical_rating_cache.py`
- `backend/tests/test_backtest.py`
- `backend/tests/test_research.py`
- `backend/tests/test_verified_history.py`
- `docs/API_REFERENCE.md`
- `docs/BACKTESTING_METHODOLOGY.md`
- `docs/FINANCIAL_CALCULATIONS.md`
- `docs/PERFORMANCE_BENCHMARKS.md`
- `docs/research/README.md`
- `docs/workspaces/BACKTESTING.md`
- `frontend/src/components/charts/TimeSeriesChart.tsx`
- `frontend/src/components/portfolio/PositionChart.tsx`
- `frontend/src/components/tables/TradesTable.tsx`
- `frontend/src/pages/BacktestingPage.tsx`
- `frontend/src/preferencesBackup.ts`
- `frontend/src/services/api.ts`
- `frontend/src/services/backtestService.ts`
- `frontend/src/services/financialResponse.ts`
- `frontend/src/services/strategyParameters.ts`
- `frontend/src/styles/workspaces.css`
- `frontend/src/types/api.ts`
- `frontend/tests/browser/conftest.py`
- `frontend/tests/browser/test_journeys.py`
- `frontend/tests/browser/test_workspace_refresh.py`

### Removed and regenerated production files

The production build replaced obsolete hashed assets. The status below uses `??` for new bundles, `M` for changed entry points and `D` for superseded bundles, relative to upstream `main`. The prior working-tree build is preserved locally.

```text
 D frontend/dist/assets/AnalysisPage-B-in9oF3.css
 D frontend/dist/assets/AnalysisPage-D9yhck8B.js
 D frontend/dist/assets/BacktestingPage-BFk-pD2J.js
 D frontend/dist/assets/Badge-ndm8MiEo.js
 D frontend/dist/assets/DateField-BV4gi6oR.js
 D frontend/dist/assets/Field-jqsz4KHu.js
 D frontend/dist/assets/NewsPage-GFDA1q5G.js
 D frontend/dist/assets/PortfolioPage-Be3elApU.js
 D frontend/dist/assets/Select-Ddq52OHU.js
 D frontend/dist/assets/Stat-CEOHFL6F.js
 D frontend/dist/assets/SuperViewPage-BOEy7oWW.css
 D frontend/dist/assets/SuperViewPage-DHha0JQ2.js
 D frontend/dist/assets/chartDisplay-DLII-ISn.js
 D frontend/dist/assets/index-DYA34KGV.js
 D frontend/dist/assets/index-DecXA1B9.css
 D frontend/dist/assets/newsService-BZJ81fJy.js
 D frontend/dist/assets/preferences-CSlJ94xg.js
 M frontend/dist/index.html
 M frontend/dist/preferences.html
?? frontend/dist/assets/AnalysisPage-G5CUIvit.js
?? frontend/dist/assets/AnalysisPage-G9pAAAml.css
?? frontend/dist/assets/BacktestingPage-3353JP-1.js
?? frontend/dist/assets/Badge-DF9Z78JB.js
?? frontend/dist/assets/DateField-BYn6e4q5.js
?? frontend/dist/assets/Field-C-zAfq9V.js
?? frontend/dist/assets/NewsPage-BG-RWURc.js
?? frontend/dist/assets/PortfolioPage-CDU-vDcq.js
?? frontend/dist/assets/PositionChart-Cao99cgL.js
?? frontend/dist/assets/Select-4fBynr6-.js
?? frontend/dist/assets/Stat-B9bhH4bH.js
?? frontend/dist/assets/SuperViewPage-B3d6lZFD.js
?? frontend/dist/assets/SuperViewPage-B6b0od02.css
?? frontend/dist/assets/analyticsSnapshotLoader-BLwTMaih.js
?? frontend/dist/assets/chartDisplay-dRskz8g-.js
?? frontend/dist/assets/index-BZ_JmYLa.js
?? frontend/dist/assets/index-D1fNbjfB.css
?? frontend/dist/assets/newsService-LUacp6qG.js
?? frontend/dist/assets/preferences-DScKiQtW.js
?? frontend/dist/assets/snapshotHydrator-3tv0NrjB.js
```
