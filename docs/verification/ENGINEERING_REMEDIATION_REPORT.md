# Tradely engineering remediation report

## Release assessment

The remediation branch restores experiment workflows, ties results to the immutable simulation request, and brings compatibility simulations and reproduction under the same worker as queued jobs. The historical incident still requires owner action. The default branch is public and unprotected, and exposed data remains reachable from its published history. Treat the local changes as a review candidate.

The clean starting revision was `057d8629def463dc5a49d2fa3966e34aa9c9f3ad` on both local and fetched remote main. The final code and distribution revision is `3613b3ce85206828c45a6c87faac2027c281250d` on `engineering-remediation`. This report and the inventory are in its documentation follow-up. Application data, backups and settings were preserved. All write, migration, recovery and benchmark verification used disposable database paths.

See the [baseline](ENGINEERING_REMEDIATION_BASELINE.md), [file inventory](FILE_REVIEW_INVENTORY.csv), and [owner procedure](../security/REMEDIATION.md).

## Architecture and compatibility

| Boundary | Starting behavior | Review candidate |
| --- | --- | --- |
| Backtest request identity | Browser compared instrument, strategy, timeframe and variant | Preflight and results use a versioned digest of the same validated inputs. The result, dataset and comparison have distinct identities. |
| Historical freshness | Browser inferred freshness from the selected form fields | A newer retained series revision changes the displayed status after a completed run or window focus. The series revision applies to the full local series, including changes outside a fixed evaluation window. |
| Research admission | The synchronous compatibility route and reproduction ran outside the queued worker | A single worker serves up to four admitted operations, including compatibility work. The legacy HTTP response shape, zero-cost defaults and simulation path are preserved. The synchronous route retains its existing validation flow. |
| Duplicate submission | The journal recovered the same client ID. A simultaneous request with another ID could start the same work twice. | Canonical duplicates share one active operation. Each accepted ID can poll the result and survive server restart. Cancellation applies to the shared operation. |
| Request protection | Preflight had a concurrency pool and shared the global write rate budget | History preflight, research control and application data writes have independent rates. Requests over capacity receive 429 and a retry delay. |
| Experiment workspace | The compact result omitted available trade, statistic and study components | Closed panels leave the summary and equity curve prominent. Opening the ledger, statistics, study or price inspection loads the relevant component and data. |
| Storage | SQLite portfolio, gzip research manifests and disposable SQLite read indexes | Portfolio schema and archive format retained. Corrupt secondary metadata falls back to the authoritative manifest. A small journal table adds active-request aliases. |

The React/TypeScript, FastAPI, SQLite and Lightweight Charts distribution remains local-first. The left rail, black surfaces, focused Backtesting results and chart-only SuperView were retained. Existing research archives open through the same format. Exact replay still checks the recorded source and dependency digests. Earlier archives affected by the calendar source update need their original source checkout for exact replay.

## Issue resolution matrix

| ID | Severity | Evidence and root cause | Changes and affected files | Regression evidence | Status |
| --- | --- | --- | --- | --- | --- |
| SEC-01 | Critical | Public refs reach environment configuration, SQLite and sidecars, portable archives and captured application state. Cleaning the index left previous blobs reachable. | Current guards extended in `.gitignore` and `check_backup_limits.py`. Isolated audit and filtering rehearsals used copies of main and all four PR heads. | Redacted metadata and content scans, Git object checks and tip-tree comparison | Requires owner action |
| SEC-02 | High | GitHub reported no effective main rules, required checks or protection. | Owner procedure gives the exact 12 CI contexts and read-only workflow permissions. | Authenticated repository, branch, protection, rules, rulesets and workflow permission metadata | Requires owner action |
| SEC-03 | High | Common browser authentication exports and rotated logs could evade path guards if force-added. | Recognize storage-state exports, browser profile directories and rotated log names in the ignore rules and guard. | Repository guard cases and staged scan | Resolved |
| SEC-04 | Medium | Loopback protects the network boundary. The same local account can read files and make requests. | Reviewed `local_access.py` and documented the trust boundary. Host, origin, body-size and CSP checks remain active. | Local-access and backup suites | Partially resolved |
| BT-01 | High | The browser failed to inspect venue assumptions because the trade disclosure was absent. | Lazy ledger, chart and detailed statistics through `BacktestResults` and `BacktestDisclosure`. | Original venue assertions kept. Added a bounded ledger, CSV and candle-inspection journey. | Resolved |
| BT-02 | High | A configuration edit could leave an old result labeled as current. | Added `request_identity.py` and `backtestStatus.ts`. Include resolved identity, strategy defaults/version, requested period, direction, execution and venue constraints, and separate costs. | Field perturbation, normalization, job/reopen, and browser draft-edit tests | Resolved |
| BT-03 | Medium | Dataset revision and comparison compatibility are separate from request equality. | Distinguish newer retained series, mismatching requests and noncomparable research conditions. | Result-status tests for changed series, stale requests and legacy archives | Partially resolved |
| UI-01 | High | Reproduction, detailed stats and studies had backend/component implementations but no workspace entry point. | Restored compact disclosures, archive export/reproduction and confirmed recoverable removal. | Browser study entry, download, reproduction, metadata, remove and responsive journeys | Resolved |
| ARC-01 | Medium | Invalid secondary metadata could hide readable experiment data. Missing or damaged completed archives could leave tracking controls occupied. | Fall back to the manifest and release tracking on a terminal 404/410/422 archive response. | Archive/workflow routes and browser terminal recovery | Resolved |
| API-01 | High | Preflight used application write quota despite performing a computational history check. | Independent rate windows in `local_access.py`, structured backpressure and bounded, server-directed client retries. | 120-request isolation and independent pool tests | Resolved |
| API-02 | High | Compatibility simulations and exact reproduction could bypass the single research worker. | Route both through `ResearchJobs.run_compatibility`. Cancel on disconnected requests before final saving. | Shared-worker cancellation test and compatibility API suites | Resolved |
| API-03 | Medium | Request pressure varies with open tabs, archives and market-provider work. | Same-tab history requests share in-flight results and serialize obsolete drafts. Backpressure remains bounded server-side. | Rapid browser edits, busy preflight recovery and job tracking journeys | Partially resolved |
| JOB-01 | High | Distinct IDs could start duplicate active jobs and a failed status write could show a false completion. | Bounded journal aliases, terminal failure reporting and cancellation persistence in `jobs.py`. | Alias restart, lost response, queue cancellation and journal fault injection | Resolved |
| FIN-01 | High | Financial conclusions depend on executable timestamps, basis, costs and exact realized equity. | Retained the calculation pipeline. Added undefined-statistic and nonpositive-equity checks alongside independent reconciliation. | Deterministic P&L, causality, session, portfolio, backup and migration fixtures | Resolved |
| DATA-01 | High | NSE and BSE schedule handling omitted the October 2025 shortened Muhurat session. | Added sourced windows and marked the special intraday bars signal-ineligible pending listing-level auction evidence. | NSE/BSE fixtures and strict 4H partial remainder check | Partially resolved |
| DATA-02 | High | Yahoo retained gaps in specific AAPL intraday windows. NSE calendar coverage is estimated. | Retained strict refusal and exploratory quality reporting. Verified the provider matrix in disposable storage. | Live Binance BTCUSDT, Yahoo AAPL and Yahoo RELIANCE controls | Blocked by external dependency |
| DATA-03 | High | Spot data and public derivatives statistics lack the historical contract, margin, marking and liquidation evidence needed for derivatives simulation. | Kept futures at market statistics. | Futures instrument refused by backtest catalog. [Prior derivatives data audit](BACKTESTING_PHASE_II.md#live-provider-verification) | Blocked by external dependency |
| RES-01 | Medium | Batch summary counted requests without distinguishing new simulations from reused trials. | Batch CLI reports executed/failed trials, reused checkpoints, resumed ledger trials and duplicate requests. | Staged 100, 1,000 and 10,000 simulations and repeat resumes | Resolved |
| RES-02 | Medium | Full independent strategy qualification requires complete observations, broader market evidence and prospective holdouts. | Retained separate candidate sets, bounded, checkpointed experiments and explicit qualification. | Live study attempt and deterministic throughput fixture | Deferred with justification |
| PERF-01 | Medium | Performance evidence was needed for the current commit rather than historical reports. | Repeated pipeline, workspace and compact browser measurements against the baseline. | See measured workloads below. | Partially resolved |
| TEST-01 | High | The last hosted main run failed Browser journeys. A review branch needs a fresh hosted run. | Restored behavior, reconciled focused-layout assertions, and ran local verification. | Final suite and generated bundle verification below | Partially resolved |
| TEST-02 | Medium | The 90% branch-coverage goal and 85% important-module goals require more failure-path evidence. | Added regressions for the corrected behavior. Kept existing CI thresholds. | Final coverage below | Deferred with justification |
| TEST-03 | Medium | Hosted job annotations reported Node 20 action deprecations. CI checked the production bundle and skipped direct regeneration of the indicator contract. | Pinned Node 24 action releases and added the contract export check on Linux. | Official pinned action manifests, workflow validation and local byte comparison | Partially resolved |
| DOC-01 | Medium | Backtesting docs pointed users to API-only tooling and the history runbook named a retired branch. | Updated workspace, API, research and security docs with current routes and owner instructions. | File inventory and factual review | Resolved |
| ARCH-01 | Medium | Several large modules still combine data retrieval, orchestration and presentation. | Focused extraction on request identity, status and disclosure. Broader module decomposition needs isolated caller and performance review. | Targeted source inspection, lint and type checks | Deferred with justification |

## Historical security evidence and owner actions

The current main history scan reported two environment path findings, five SQLite database signatures, two SQLite journal signatures, 19 compressed archive signatures, six possible credential assignments and two possible session-cookie matches. A path or blob can contribute more than once across revisions. Credential validity and actual access remain unverified.

Representative starting revisions include `e79cfc569e10416859b17c527c807490b77f1149` for the environment and database, `e6e15ba39f9793bf7fd3dc497d93a8a9db43a8bb` for SQLite sidecars, `9d3a34823005a319a48016817428827d3bf69afa`, `6c4ced3eae9a639fd833e61a01548e8f49eae907`, `36722de73578b17f49a5a2a27e50e7d05afa855a` and `d18025954ef224bb75a0ccd5005518c3aaa6d3bc` for portable backups, and `74b77dd3f7d1566f8c059c40283fd2ca75ab3242` for saved browser content.

The first rehearsal left 53 path findings and one compressed artifact signature on main and PR 4. The second used 50 additional exact paths in an owner-restricted local candidate manifest. Git object verification passed, the candidate main tip tree matched the original main tip tree, and both guards returned zero findings across the five copied refs. The candidate was a local verification exercise. Keep its private path list and commit maps outside Git.

Privately review and rotate affected credentials, assess visibility and copies, and approve any production rewrite separately. GitHub Support is required for review of upstream PR refs and caches. Enable the exact checks and restrictions in the [owner procedure](../security/REMEDIATION.md). The role used for the review had access to read settings. Repository settings and remote refs were left as observed.

After any approved rewrite, recreate the review branch on sanitized main and transplant the remediation commits. Merging its original ancestry would restore links to the exposed history. Use the same simulation source, dependency lock and checkout line endings when reproducing archives created with an earlier source digest.

## Financial and data verification

Independent deterministic tests compare signed P&L, separate fees and slippage, expectancy, profit factor, daily Sharpe and Sortino, CAGR, Calmar, close-marked drawdown, exposure and the cost-adjusted benchmark. Edge cases include zero trades, all gains, all losses, break-even, nonpositive ending equity and the defined null/infinite ratio cases. The execution tests cover delayed and simultaneous publications, next eligible opens, same-bar ordering, worse gap fills, final liquidation and full-duration signal observations. The portfolio suite separately verifies Decimal FIFO, long/short closes, fee allocation and currency isolation. See [calculation and execution conventions](FINANCIAL_CORRECTNESS.md).

The NSE/BSE fixtures produce one full 4H candle and a separate 2h15m execution remainder on an ordinary cash-equity session. The October 21, 2025 special cash session contributed a one-hour observation without signal eligibility. The 2026 special session retains the conservative latest continuous close where auction eligibility differs by listing. This extends exploratory session coverage without certifying historical calendars or filling unknown observations. [NSE 2025 special session](https://nsearchives.nseindia.com/content/circulars/CMTR70319.pdf), [BSE 2025 notice confirmation](https://www.bseindices.com/Downloads/MediaRelease/Special_Trading_Session_for_BSE_Indices_20252609.pdf), [NSE 2026 special session](https://archives.nseindia.com/content/circulars/CMTR76941.pdf)

| Live instrument | Intervals | Observed result for windows ending December 21, 2026 |
| --- | --- | --- |
| BTCUSDT, Binance Spot | 1H, 2H, 4H, 1D | Verified, with 744, 372, 366 and 91 evaluated signals respectively. |
| AAPL, Yahoo Finance | 1D | Verified, with 64 evaluated signals. |
| AAPL, Yahoo Finance | 1H, 2H, 4H | Strict refused. The November 5 gap affected all three, and the 4H sample also had an earlier close gap. |
| RELIANCE, Yahoo Finance | 1H, 2H, 4H, 1D | Strict preflight refused the estimated calendar. Exploratory runs evaluated 120, 60, 40 and 61 signals. |
| BTCUSDT perpetual | Backtest request | Catalog returned 404. Further derivatives simulation requires point-in-time contract specs, funding, marks, margin tiers, liquidation and settlement evidence. |

## Research throughput and performance

Benchmarks used an Intel Core i7-1185G7 on Windows 11 Pro with Python 3.12.13. The batch benchmark used two workers and one immutable synthetic dataset of 720 1H observations. Each plan used separate chronological training and validation windows followed by a sealed holdout. These are throughput measurements for deterministic inputs.

| Planned attempts | Executed while sealed | Newly executed on reveal | Failed | Reused on full resume | Sealed / reveal / resume seconds | Final disk bytes |
| ---: | ---: | ---: | ---: | ---: | --- | ---: |
| 100 | 99 | 1 | 0 | 100 | 6.327 / 1.692 / 0.018 | 509,511 |
| 1,000 | 995 | 5 | 0 | 1,000 | 29.722 / 2.276 / 0.040 | 4,644,254 |
| 10,000 | 9,950 | 50 | 0 | 10,000 | 279.252 / 11.986 / 0.265 | 46,062,531 |

Each scale used one cold batch, one reveal and one resume. The resumed batches executed zero new trials. The measured fixture supports 10,000 controlled simulations. Linear extrapolation from its measured runtime and disk use gives about 49 minutes and 461 MB for 100,000 trials on the same two-worker workload. Longer datasets, checkpoint density and contention can change those estimates. Larger stages need a broader parameter space, recovery and worker-memory measurements, and representative longer datasets. The batch CLI caps one ledger at a one-million-attempt budget. A ten-million-trial campaign also needs coordinated partitions and a campaign-wide trial and holdout policy. Interactive studies retain smaller attempt budgets and their own statistical families.

The live BTCUSDT and ETHUSDT study exercised each timeframe independently. Six sealed studies covered zero and 10 bps per side. Three zero-cost reveals completed with the original candidates and checkpoints. Each timeframe executed 30 new trials with zero failed trials and reused 14 checkpoints. All three timeframe families retain an untested qualification. The live AAPL and RELIANCE data controls above established provider behavior, not equivalent strategy qualifications.

On the 100,000-candle, 2,083-trade archive fixture, 12 identical-result samples measured 32.10 / 65.60 ms median/P95 for indexed trade paging, 7.74 / 10.18 ms for indexed 512-candle reads and 5.09 / 7.35 ms for indexed compact reopen. Full-file equivalents took 254.26 / 327.53 ms, 412.65 / 506.58 ms and 358.72 / 430.06 ms. That indexing capability predates this remediation. The single cold trade and price index builds took 636.68 and 500.62 ms. The compressed archive used 2,344,483 bytes and the regenerable index used 24,809,472 bytes.

### Paired pipeline and workspace samples

The table records median / P95 milliseconds from three samples per fixture. Both builds produced the same trade counts. On this machine, exact warm lookups were at or below 0.03 ms across the paired runs. Concurrent verification and three samples per cell make the elapsed-time comparisons noisy.

| Candles | Fixture | Trades | Cold simulation before → after | Archive write before → after | Reopen before → after |
| ---: | --- | ---: | --- | --- | --- |
| 10,000 | Low | 0 | 241.92/249.82 → 103.66/129.74 | 213.58/264.83 → 104.91/106.21 | 95.22/103.37 → 45.56/45.74 |
| 10,000 | High | 209 | 224.11/284.24 → 140.46/144.22 | 131.31/132.63 → 82.07/85.21 | 53.52/53.57 → 37.97/43.41 |
| 50,000 | Low | 0 | 670.76/822.10 → 510.17/552.97 | 688.95/736.69 → 529.33/604.27 | 250.04/321.40 → 257.74/280.80 |
| 50,000 | High | 1,042 | 924.43/927.33 → 938.82/1,316.82 | 474.36/530.06 → 528.10/546.46 | 171.59/233.44 → 257.10/317.98 |
| 100,000 | Low | 0 | 830.31/1,130.91 → 889.57/1,019.21 | 944.90/967.98 → 1,284.29/1,402.37 | 364.50/407.07 → 468.95/483.85 |
| 100,000 | High | 2,083 | 1,218.53/1,242.46 → 1,536.63/1,808.54 | 731.47/959.82 → 1,108.22/1,174.66 | 302.80/304.94 → 382.46/420.83 |

Paired peak process working sets were 340,533,248 and 341,278,720 bytes. The 100,000-bar high-trade SQLite range read measured 458.90/493.54 → 486.10/523.11 ms. The workspace driver's first HTTP-ready startup took 4,308 → 3,357 ms and three restart samples measured 3,297/3,769 → 2,732/3,737 ms. The empty Watchlist cold load measured 282/409 → 184/233 ms and the warm reload measured 83/105 → 52/60 ms with seven samples each. The empty watchlist endpoint measured 6.79/8.01 → 5.38/5.90 ms and canonical-instrument search 3.48/4.32 → 2.94/3.76 ms, with 20 samples each. Individual instrument/timeframe switch, populated analytics refresh and full watchlist refresh timing remain open.

The quieter 100,000-candle repeat used five samples per fixture. The high-trade cold simulation measured 1,194.94/1,789.94 → 1,344.78/1,642.34 ms, archive write 784.04/1,087.07 → 880.31/941.26 ms, and reopen 302.66/561.94 → 290.53/405.09 ms. Peak working set was 338,546,688 → 340,328,448 bytes. The low-trade cold simulation measured 770.63/1,041.02 → 793.15/797.19 ms. The high-trade median remains higher in the repeat, while the P95 and archive reopen improved. Sample size limits conclusions about a persistent change in throughput.

An isolated Chromium comparison measured the time from Run Backtest to the compact equity curve. Each row uses five independent contexts with the same synthetic responses and excludes provider and scheduler latency.

| Candles | Baseline median / P95 ms | Candidate median / P95 ms |
| ---: | ---: | ---: |
| 10,000 | 78.5 / 100.1 | 78.0 / 92.2 |
| 50,000 | 77.3 / 132.9 | 76.6 / 102.3 |
| 100,000 | 125.9 / 155.2 | 93.5 / 136.6 |

Chromium reported no tasks at the 50 ms threshold during those samples. At 100,000 bars the largest JavaScript heap sample was 7.36 → 7.70 MB. These measurements reflect mocked compact results, including the visible equity curve and closed advanced disclosures.

All six workspace routes loaded during the workspace capture, with no horizontal overflow reported at the eight sampled widths. Browser tests separately exercised the populated Backtesting disclosures at 390, 768, 1024, 1366 and 1920 px. The workspace benchmark initially reused an earlier capture path. The prior 12 captures were restored from their tracked copies and the new ones were retained under `.work/remediation-workspaces-after`. The benchmark now accepts an explicit `--output` path.

The populated workspace motion capture passed separately. Six cached timeframe changes retained the existing chart canvas. Across 75 recorded frame intervals, median/P95 was 16.7/16.8 ms. Dragging the analytics watchlist divider also retained the canvas, with 16.7/16.7 ms across 86 intervals. The sidebar reversal sample had 16.7/33.4 ms across 65 intervals. Request-to-chart latency requires separate timing.

## Final verification

| Check | Evidence |
| --- | --- |
| Python lint, security lint and mypy | Passed. Mypy checked 94 modules. |
| Backend branch-inclusive pytest | 607 passed and 85.64% coverage on Python 3.12. The detached baseline measured 569 and 85.50%. |
| Important branch-inclusive modules | Backtesting API 70.13%, resolver 65.76%, history 69.89%, execution 100%, performance metrics 98.51%. The 90% overall and 85% important-module targets remain open. |
| Frontend | 246 Vitest cases across 42 files, ESLint with zero warnings, TypeScript, and production build passed. |
| Browser | 93 passed in the full offline invocation, with 8 opt-in skips. The separate motion capture passed. Seven real-data-only browser cases remained outside local verification. |
| Archive, storage and launcher | Disposable tests covered SQLite migrations, financial transactions, backup/restore, archive reads and exact same-engine replay. The Windows Python 3.12 launcher passed fresh install, damaged dependency recovery and reuse with seeded record preservation. Git Bash passed the `run.sh` syntax check. |
| Windows version checks | 53 targeted request identity, access, and workflow tests passed on each of Python 3.11.9, 3.13.5 and 3.14.7 in separate environments. The full local suite ran on Python 3.12.13. |
| Dependencies and assets | Python `pip-audit --strict` and `npm audit --audit-level=high` reported no vulnerabilities. The lockfile export and generated indicator contract matched. All 32 distribution files matched byte for byte between Node 22.24.0 and 24.20.0. |
| Git guards and workflow | Staged secret and backup guards passed. `actionlint` 1.7.12 accepted the updated CI. Official pinned action manifests use Node 24. The previous hosted annotations reported Node 20 deprecation and no ESLint deprecation in the inspected frontend, browser and guard jobs. |
| Hosted follow-up | The baseline hosted run passed 11 of 12 jobs, including Windows, Linux and macOS backend jobs and the supported launcher matrix. Its Browser journeys job failed. Hosted execution for the local remediation revision remains pending. [Baseline Actions run](https://github.com/Ralware/Tradely/actions/runs/51747608176) |

The local suites still show dependency warnings from Starlette's test client and Pandas/NumPy calendar handling. Fixing them requires a compatible upstream update or a separate test-client transition. The pinned runtime dependencies were retained.

The inventory covers 617 distinct paths spanning the baseline and candidate. It classifies 37 as corrected, nine as refactored, 28 as reviewed and retained, and 109 as generated or historical generated artifacts. The remaining 434 have inventory or automated evidence and require additional file-level review. See the [path-by-path record](FILE_REVIEW_INVENTORY.csv).

## Engineering scorecard

| Category | Starting point | Assessment after remediation |
| --- | --- | --- |
| Architecture | Local-first with large coordinators | Request identity and status have explicit, independently testable responsibilities. Broader restructuring remains open. |
| Backend | Compatibility simulations bypassed the queue | One worker and recoverable duplicate IDs. Multi-tab stress and fault coverage remain selective. |
| Frontend | Focused result omitted advanced workflows | Disclosed trade, statistic and study tools. Validated response boundaries and responsive-layout evidence. |
| Financial correctness | Existing deterministic reconciliation and gap protections | Added undefined ratio and nonpositive-equity fixtures. Live coverage boundaries remain explicit. |
| Backtesting | Partial stale-result check | The canonical request, exact dataset and comparison conditions have distinct identities. |
| Research | Independent timeframes and sealed plans | Added staged measured execution and resume. Strategy qualification remains open. |
| Security | Public exposure and shared write rate budget | Stronger local isolation and guards. Public history remediation and rules require owner approval. |
| Performance | Archive indexes and previous benchmark reports | Reproduced the indexed paging benefit. Paired runtime samples are variable. |
| Testing | One browser failure and important coverage gaps | Regression tests exercise reported defects. Hosted re-verification and higher coverage remain open. |
| Documentation | Stale workflow and history instructions | Current workflows, owner procedure and explicit file review depth are recorded. |
