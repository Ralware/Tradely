# Tradely backtesting engineering report

## Executive summary

Phase II started on `main` at `09073565d0d2b678b7d3a6e7f23416e5f5d22143`. The local head and upstream head matched before editing. The final revision is the working tree on that base with engine `2.3.0` and comparison schema `2`.

Execution consumes available observations chronologically and refuses windows with zero causally evaluable signals. The local scheduler recovers accepted requests by client ID, frees a cancelled queue slot immediately, and reports unsuccessful studies. Research can register immutable observations without simulating the final period. Saved experiments retain their portable data files and stream detail through a regenerable read index. The browser retains its compact result architecture and black workstation layout.

Strict live data blocked the AAPL 4H samples and recent AAPL intraday samples with unrepaired coverage gaps. The AAPL 1H and 2H control periods passed. Indian strict coverage remains unavailable for the tested calendar. All evaluated strategy candidates remain unqualified for production.

## Issue resolution

| ID | Severity | Baseline reproduction and root cause | Resolution and files | Regression or verification | Status |
| --- | --- | --- | --- | --- | --- |
| BT-01 | Critical | Two signals arrived together. The simulator selected the newest row and missed the earlier exit, so the position reached final liquidation. | Ordered publication cursors, per-position management and latest-entry semantics in `observations.py` and `backtest.py`. | `test_delayed_exit_survives_later_publications`, simultaneous stop and stale entry fixtures | Resolved |
| BT-02 | High | 220 warm-up rows plus one delayed evaluation row returned success with zero evaluated signals. | Shared causal eligibility in preflight, validation and engine. Job failure and completed zero-trade diagnostics are distinct. | `test_only_evaluation_bar_has_no_published_signal` and strict coverage fixtures | Resolved |
| BT-03 | High | Identical evaluation prices and different publication clocks lacked distinct comparison IDs. | Versioned canonical identity covers the effective window, carried publications, source and revisions, data policy, currency, direction, venue, account and costs. | `test_canonical_comparison_covers_publication_and_survives_reopen` | Resolved |
| BT-04 | Medium | Fresh and archived conditions could differ in JSON property insertion order. | Backend canonical digest in `experiments.py`; `BacktestResults.tsx` checks the digest and reports missing legacy evidence. | Fresh and reopened record equality, fixed-window parameter comparison tests | Resolved |
| JOB-01 | High | Cancelling one of three waiting jobs left a fourth job unable to enter the queue. | Cancels the queued future under its lock and releases capacity immediately in `jobs.py`. | `test_queued_cancel_releases_capacity_immediately` | Resolved |
| JOB-02 | High | The browser could abort before receiving the server-generated ID. | Client-generated IDs, idempotent submission, active discovery, status journal and retained archive references. | Browser drops the accepted POST response, reload/cancel journey and journal restart test | Resolved |
| JOB-03 | Medium | Startup requests could exceed the two concurrent research request slots and lose the registry. | Registry metadata uses the normal read pool. Discovery is deferred and collapsed research panels avoid repeated discovery. | Independent 4H variant journey with registry response check | Resolved |
| RES-01 | High | A budget of two could admit four actual train, validation and holdout trials. | Reserve the maximum complete plan and take a shared stage budget in the direct, online and batch runners. Checkpoint reuse is reported separately. | `test_direct_trial_budget_reserves_out_of_sample_attempts` and study accounting | Resolved |
| RES-02 | High | Every research dataset came from an already completed full-period replay. | Independent registration, exact sealed plan before reveal, immutable manifests and an overlap ledger in `study_requests.py`, `studies.py` and `recovery.py`. | `test_registered_study_is_sealed_then_revealed` | Resolved within observable workspace history |
| RES-03 | High | Availability of presets did not establish independent timeframe evidence. | Kept separate drafts per timeframe. Ran three candidates on BTCUSDT and ETHUSDT for each of 1D, 4H and 1H, with independent splits and cost sensitivity. | [Research results](#research-results) | Tested and unqualified |
| RES-04 | High | An all-failed study could appear completed. | Defined failed, partially completed and completed results, with per-input errors. | All-failed browser journey and mixed registered input integration | Resolved |
| RES-05 | High | Shared models and form fields assumed the Trend parameter set. | Registry-bound request and study validation with a scalar schema editor, generic presets and result fields. | A strategy with only a `period` parameter completes a fixture simulation. | Resolved for supported scalar schema fields |
| DATA-01 | High | Derived requests inherited a series-wide repair failure cooldown and could omit earlier, unrelated source coverage. | Scope cooldown to the failed window, fetch the exact native source window and preserve invalid-source diagnostics. | Live RELIANCE 2H and 4H, market integration and source regression suite | Resolved |
| DATA-02 | High | Yahoo omitted hourly bars around session boundaries; daily data returned an extra date that could contaminate quality diagnostics. | Clip the provider input to the request before normalization. A targeted missing hourly bar can be rebuilt only from a complete 15-minute sequence. | Deterministic shortened-session recovery and live Yahoo matrix | Resolved for verified provider input |
| ARC-01 | High | Every ledger page parsed and sorted the complete compressed result. Price zoom loaded every underlying candle. | Lazy verified SQLite indexes for trade ordering, filters, price ranges and compact reopen. | `test_hot_archive_queries_skip_gzip_and_respect_stable_order` and archive benchmark | Resolved |
| UI-01 | Medium | A previously implicit current date could freeze the evaluation end. | Persist explicit latest or fixed mode, and let the server choose the latest confirmed history. | Both choices restore after browser reload. | Resolved with legacy migration heuristic |
| UI-02 | Medium | The run button could be enabled while financial or venue fields were invalid. | One validated request drives preflight and submission, with separate history and configuration messages. | Browser venue workflow and timeframe draft restoration | Resolved |
| UI-03 | High | An earlier result could be visually associated with an active or changed configuration. | Retain the completed run and identify it as previous when a new job is active, fails, is cancelled, or changes its instrument, strategy or timeframe. | Reload and cancel, repeated run, and archive journeys | Resolved |
| UI-04 | Medium | Cancellation and lost submissions could leave ambiguous loading states. | Recoverable ID polling, explicit cancelling and terminal states, and slower background polling. | Lost-response and running/queued cancellation cases | Resolved |
| UI-05 | Medium | A blank ledger could obscure the difference between rejection and valid zero trades. | Show completion or rejection reasons and the unqualified entry outcome. | Zero-trade engine fixture and failed-job diagnostics | Resolved |
| UI-06 | Medium | Ledger selection could survive filtering and show an unrelated chart window. | Clear selection on filter changes, scope it to the experiment, and abort obsolete requests. | Trade paging and saved-price browser journeys | Resolved |
| UI-07 | Medium | Comparison depended on client serialization or lacked provenance. | Display canonical comparison eligibility and archived compatibility status. | Canonical digest regression and side-by-side browser journey | Resolved |
| UI-08 | Medium | Wider controls and trading details can overflow small viewports. | Wrapped form controls, scrollable ledgers, keyboard-selectable options and existing resize-aware charts. | Mobile-width and 1366 px journeys, keyboard and workspace interaction suite | Verified at tested sizes |

## Financial correctness

The strategy owns entry and exit arrays, their indicator dependencies and stop distances. The engine owns publication consumption and fills. Pending management signals are considered in their observation order and can affect only a position already open when the signal observation occurred. The first market exit in a publication batch executes at the eligible open. Earlier trailing information can tighten protection. Stale entry intents expire, and a close cannot reverse a position at the same open. Partial bars can execute and mark positions. They do not become full-duration intraday signal observations.

For quantity (q), the long gross P&L is (q(P_{exit}-P_{entry})). The short sign reverses. Net P&L subtracts both modeled execution costs. Risk sizing divides the account risk budget by the modeled per-unit loss at the stop, including both costs. Capital and venue limits can further reduce quantity. The protection model uses the opening price for a gap through the active stop and the trigger price for a possible intrabar fill. Execution times are bounded when the OHLC data does not establish an exact intrabar time.

The independent statistics fixture reconciled 40 gross P&L, 25 net P&L, 1,025 final equity, 7 commission, 8 slippage, 1.50 profit factor, 50% win rate and 4.651% maximum drawdown. It independently recomputed CAGR, Calmar, Sharpe, Sortino, the benchmark, payoff, expectancy, duration and exposure with sample statistics and the declared annualization. The engine reconciles equity and P&L at relative tolerance `1e-10` and absolute tolerance `1e-8`. Existing fixtures cover fees, shorts, stops, venue invalidation, zero trades and undefined ratios. [Backtesting methodology](../BACKTESTING_METHODOLOGY.md)

Normalized backtests use theoretical sizes. Historical order-book depth, funding, borrow costs and taxes are outside the replay. The cash benchmark and risk metrics use the recorded price basis. Market orders and risk ratios are simulations and can be undefined with insufficient observations.

## Research results

The study universe was Binance spot BTCUSDT and ETHUSDT with normalized long/short simulation. Daily was the primary timeframe. Each timeframe used its own train, validation and holdout windows, and the same three a priori channel hypotheses were tested independently. Candidate A uses 20/10 entry/exit bars. Candidate B uses 40/20 to test reduced turnover. Candidate C uses 15/7 to test a faster response. Other controls remained at the baseline. Each study reserved 16 attempts with seed 42 and selected by annualized Sharpe with at least three training trades.

| Timeframe | Dataset evaluation starts | First training cutoff | Final holdout starts | Registered rows per instrument |
| --- | --- | --- | --- | ---: |
| 1D | 2024-04-05 | 2026-01-05 | 2026-07-24 | 1,211 |
| 4H | 2025-09-17 | 2026-07-24 | 2026-11-01 | 2,986 |
| 1H | 2026-04-25 | 2026-10-12 | 2026-11-26 | 6,004 |

All periods ended on 2026-12-21 UTC. The first training fold returned the following percentages in A/B/C order. Selection, trial samples, risk ratios and drawdowns for every fold are in the raw trial records.

| Timeframe | BTCUSDT A/B/C | ETHUSDT A/B/C |
| --- | --- | --- |
| 1D | −0.90 / −0.57 / −0.80 | −2.60 / −1.36 / −3.06 |
| 4H | +1.43 / +0.78 / +0.75 | −1.71 / −3.37 / −1.23 |
| 1H | +11.41 / +9.13 / +13.73 | +9.42 / +12.30 / +14.09 |

| Timeframe and listing | Validation candidate, zero cost | Validation at 10 bps per side | Final holdout, zero cost | Holdout trades and drawdown |
| --- | --- | ---: | --- | --- |
| 1D BTCUSDT | B, +2.16% | +2.06% | C, −0.47% | 2, −0.82% |
| 1D ETHUSDT | B, −0.35% | −0.36% | B, −0.65% | 2, −0.82% |
| 4H BTCUSDT | A, −0.26% | −0.45% | A, +3.85% | 5, −2.15% |
| 4H ETHUSDT | C, −1.25% | −1.39% | A, +2.21% | 3, −1.65% |
| 1H BTCUSDT | C, +0.85% | −0.25% | C, −0.70% | 7, −1.82% |
| 1H ETHUSDT | C, −0.22% | −1.02% | C, −1.90% | 8, −2.16% |

Six sealed studies executed 14 simulations each. Three zero-cost reveals reused 42 checkpoints and executed six final trials, for 90 actual simulations in total. Cost-sensitivity studies remained sealed. Holdout gains at 4H came from five and three trades. Daily results differed by listing, and the hourly training results did not carry into the final period. These samples leave all candidates unqualified. A first recorded reveal means first in the disposable Tradely workspace and cannot establish external or prospective isolation for historical public prices.

Checkpoint reuse counts separately from newly executed simulations, and failure counts remain visible. The Bonferroni threshold uses the declared training comparisons and instrument family. Rolling windows, bounded grids and seeded random sampling use the same plan. The offline driver reserved eight attempts across two unique manifest entries and resumed both on its second invocation. The smoke manifest referenced absent datasets to verify scheduling and deduplication independently of performance. Million-attempt production-scale throughput and formal significance were outside the measured workloads. [Raw research trials](BACKTESTING_PHASE_II_RESEARCH.json)

## Live provider verification

Live probes used disposable workspaces on 2026-12-23. Requested periods ended 2026-12-21 except the separately recorded US control run, which ended 2026-11-04. All completed runs used their requested interval. Yahoo 2H and 4H were session aggregates of 1H source data. The raw evidence includes effective dates, timings, coverage, warm-up counts and reasons for refusals.

| Listing | Policy | Interval | Evaluation bars / signals / trades | Result |
| --- | --- | --- | --- | --- |
| BTCUSDT | Strict | 1H / 2H / 4H / 1D | 744/744/0 · 372/372/0 · 366/366/0 · 91/91/1 | Verified. Each had 220 warm-up bars |
| AAPL | Strict | 1D | 64/64/0 | Verified |
| AAPL | Strict control | 1H / 2H | 91/78/1 · 52/39/1 | Verified |
| AAPL | Strict recent | 1H / 2H / 4H | — | Refused. November 5 had missing hourly coverage. The 4H window also included a December 2025 early-close gap. |
| AAPL | Strict control | 4H | — | Refused. The warm-up crossed the December 2025 gap. |
| RELIANCE | Exploratory | 1H / 2H / 4H / 1D | 140/120/1 · 80/60/1 · 81/40/0 · 61/61/0 | Completed with calendar estimates. The 4H effective start shifted after 219 preceding full observations. |
| RELIANCE | Strict | 1H / 2H / 4H / 1D | — | Preflight refused the estimated NSE calendar. |
| Binance BTC perpetual | Market statistics only | — | — | Live contract, mark, funding and open interest passed. The backtesting API has no futures instrument in its supported catalog. |

The Nasdaq early close on 2026-11-27 is a real shortened session. Two complete, contiguous verified 15-minute observations repaired the missing shortened Yahoo hourly bar. Later replays correctly refused separate gaps. A regular NSE/BSE cash day spans 09:15 to 15:30 local time. Both calendar fixtures produced one full 4H observation and a 2h15m partial with separately verified opening, closing, OHLC and volume aggregation. The historical calendar and auction-eligibility limits still apply. [Nasdaq Thanksgiving notice](https://www.nasdaqtrader.com/TraderNews.aspx?id=ETA2026-69), [NSE cash sessions](https://betanseapi.nseindia.com/static/market-data/market-timings), [BSE equity circular](https://www.bseindia.com/markets/MarketInfo/DownloadAttach.aspx?attachedId=8a7fec3a-95bc-4bd2-82de-76e2a84e2915&id=20250429-51#page=38)

## Performance

Measurements were collected on Windows 11 Pro, Intel Core i7-1185G7, 16 GB RAM, Python 3.12.13, pandas 2.3.3, NumPy 2.5.5, Node.js 24.20.0 and Playwright 1.65.2. The pipeline used six candle counts, two deterministic trade-frequency fixtures and three repeats. Archive samples used a 100,000-bar run and twelve verified identical pages or windows. Browser samples used the previous and current production builds with the same compact fixture.

At 100,000 high-frequency candles, the baseline had 2,083 trades, median cold simulation 11,294.90 ms and P95 13,089.48 ms. After detaching unused timing metadata and reusing indicator components, the release workload took 1,343.89 ms median and 1,375.50 ms P95, an 88% lower median. Indicator median fell from 5,794.74 ms to 245.22 ms. Peak process working set fell from 441,958,400 to 341,692,416 bytes. Exact warm hits remained at or below 0.01 ms. Comparison payloads use the same compact path. Full records grew slightly from extra execution provenance. Delayed-publication semantics changed for affected inputs.

| 100K archive operation | Previous median / P95 ms | Indexed median / P95 ms |
| --- | ---: | ---: |
| Trade page | 295.40 / 456.62 | 40.79 / 57.27 |
| 512 price observations | 499.64 / 709.24 | 9.77 / 21.22 |
| Compact reopen | 416.94 / 622.28 | 5.44 / 13.50 |

That run used a 2.34 MB verified compressed archive and a 24.81 MB regenerable SQLite cache. First reads incurred 0.63 s for building the trade and compact views and 0.40 s to index the price observations. The index builds transactionally on first access, deduplicates candle rows by dataset ID, and checks source file identity before reuse. The candle repository uses the `(series_id, opened)` primary-key range plan. SQLite retrieval at 100K high-frequency observations took 485.94 ms median, up from 390.21 ms in the baseline. The query plan continued to use the range index. Archiving and serialization remain visible costs. [Raw performance and provider measurements](BACKTESTING_PHASE_II_MEASUREMENTS.json)

The release compact-only Chromium comparison at 100K measured 144.7 ms before and 158.5 ms after, with P95 improving from 228.8 ms to 175.7 ms. JavaScript heap fell from 9.07 MB to 8.68 MB. The previous build had one measured 54 ms long task. The release had none at or above the 50 ms threshold. Phase I's 2,459.5 ms full-result browser path is a separate historical benchmark.

The 25K direction fixtures executed 521 long-only trades, 521 short-only trades, 522 long/short trades, and zero flat-market trades. Median statistics time was 32.82 ms. Six otherwise identical Donchian variants took 2,700.72 ms with component caches cleared between trials and 1,894.43 ms with reuse. The latter recorded 35 indicator hits and the same trade counts. Four simultaneous job submissions completed in 1,170.43 ms with one worker.

## Verification and migration

| Check | Evidence |
| --- | --- |
| Backend pytest | 553 passed, zero failures or skips. Branch-inclusive coverage 84.44% with the existing 75% threshold. |
| Frontend Vitest | 240 passed across 41 files. |
| Chromium journeys | 80 passed in the full run. Five additional release cases passed for provider and data errors, an evaluated zero-trade run, equivalent and incompatible comparisons, and partial studies. Eight cases were skipped. Seven require an opt-in real workspace URL. One records opt-in video and motion traces. |
| Live adapter contracts | Three passed for Binance spot, Binance perpetual statistics and Yahoo equity. |
| Ruff and mypy | Passed, including the CI unsafe-operation rule set and 92 typed source files. |
| ESLint, TypeScript and production build | Passed. Production assets were regenerated. A separate build produced byte-identical assets. Browser journeys used a frozen copy of the release build. |
| Runtime dependency audits | Python `pip-audit` found no known vulnerabilities, and npm reported zero vulnerabilities. |
| Secret and backup guards | Passed. The worktree diff had no whitespace errors. |
| Launcher and recovery | Windows fresh hashed installation, isolated corrupt-package recovery, clean shutdown and healthy repeat startup passed. The disposable portfolio bytes were preserved. |
| Existing workspace compatibility | 17 current archives reopened with source verification and the existing SQLite database was inspected read-only. The candle schema contained 1,243,829 rows across 128 series. |

Existing gzip archives retain their IDs. Legacy records lacking Phase II comparison provenance open with an unverified comparison state. Exact execution reproduction requires the archived strategy source digest and dependency versions. Job metadata is retained for up to 24 hours and 128 entries. Interrupted backtests can be resubmitted and studies resume from completed checkpoints. Research bundles preserve registered data and, with the study option, manifests, trials and reveal history.

Previously saved date settings could not distinguish implicit today from an explicit fixed date. Migration retains a legacy end as fixed when a legacy start and end both exist, and otherwise opens in latest mode. Both modes are visible in the restored form.

The local interactive queue intentionally uses one worker and at most three waiting jobs. It relies on bounded provider I/O, bounded request size, cancellation checkpoints and memory-bounded caches. Offline process isolation is provided for independent small study families. Per-job hard memory quotas and a million-trial capacity run were outside verification. Browser evidence covers normal, mobile-width, resize and keyboard journeys. The fixture suite does not establish every display and browser zoom combination or exercise user-data-only journeys.

## Architecture

```mermaid
flowchart LR
    P[Binance and Yahoo] --> N[Normalize and align sessions]
    N --> DB[(Candle repository)]
    DB --> Q[Read retained range and repair reachable gaps]
    Q --> V[Validate basis, coverage, duration and publication]
    V --> R[Prepared observations]
```

```mermaid
flowchart LR
    FR[Full completed observations] --> I[Indicators and decision arrays]
    I --> PP[Publish in causal order]
    PP --> EO[Next eligible execution open]
    EO --> ST[Market exits, stops and entries]
    ST --> CL[Close marks and final liquidation]
    CL --> S[Reconcile P and L and statistics]
```

```mermaid
stateDiagram-v2
    [*] --> Queued: Accept client identity
    Queued --> Preparing
    Queued --> Cancelled
    Preparing --> Fetching
    Fetching --> Repairing
    Fetching --> Validating
    Repairing --> Validating
    Validating --> Indicators
    Indicators --> Simulating
    Simulating --> Saving
    Saving --> Completed
    Preparing --> Trials: Study
    Trials --> Completed
    Trials --> PartiallyCompleted
    Trials --> Failed
    Simulating --> Cancelling
    Cancelling --> Cancelled
    Preparing --> Interrupted: Server restart
```

```mermaid
flowchart LR
    DS[Register verified dataset] --> M[Freeze candidates, settings, seed and splits]
    M --> B[Reserve complete attempt budget]
    B --> T[Train and select on prior data]
    T --> VA[Validate and checkpoint]
    VA --> Seal[Seal exact plan]
    Seal --> Re[Explicit holdout reveal and overlap ledger]
```

```mermaid
flowchart LR
    Sim[Completed simulation] --> E[(Immutable experiment)]
    Sim --> D[(Shared immutable dataset)]
    E --> X[(Regenerable read index)]
    D --> X
    X --> Detail[Compact results, SQL pages, price windows and CSV]
    E --> Replay[Verified replay or export]
    D --> Replay
```

```mermaid
flowchart LR
    Strategy[Registered strategy] --> Model[Parameter schema and constraints]
    Strategy --> W[Warm-up, capabilities and optimization axes]
    Strategy --> Signal[Causal decision arrays]
    Model --> API[Backtest and study requests]
    Model --> Editor[Browser parameter editor]
    W --> API
    Signal --> Engine[Shared execution and statistics]
```

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as Local API
    participant J as Job queue
    participant S as Archives and index
    B->>A: Preflight and submit with request ID
    A->>J: Accept or return existing job
    loop Until terminal
        B->>A: Poll or cancel by ID
        A->>J: Read state
    end
    J->>S: Save complete experiment
    B->>A: Request summary, trade page or price window
    A->>S: Verify source and serve bounded result
```
