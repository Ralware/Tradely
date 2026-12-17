# Main branch cleanup and local verification, 17 December 2026

Local main and origin/main point to d58a253ac14b9d2e7c1e0ee8d7c693e1397ddf60. Changes remain uncommitted. Branch configuration, history and visibility remain unchanged.

## File review and disposition

The [inventory](CODE_CLEANUP_FILE_INVENTORY.csv) accounts for 508 present files and 33 cumulative removals. The original 526 records remain. Thirteen new bundle slots reflect the final fingerprinted filenames and two new source paths cover time indexing and storage tests. The inventory contains zero pending and zero partial rows. The 332 pending and 44 previously targeted entries each have a file-specific review note and verification scope. The two records for this report and the ledger were reconciled as part of that pass.

Review combined source inspection with programmatic analysis. Python checks traversed function definitions, call sites and exception handling, with coverage recorded separately. Frontend checks examined the import graph, effects, cleanup paths, conditions and tests. Documentation checks included local references, version context and current commands. Inspection depth varied by risk. The review used automated source analysis and targeted reading. It does not certify that every line was manually inspected. Archived captures are retained for integrity and historical context only.

| Disposition | Entries |
|---|---:|
| Reviewed without code changes | 359 |
| Cleaned | 45 |
| Refactored | 47 |
| Regenerated | 23 |
| Retained intentionally | 34 |
| Safely removed | 33 |

## Local checks

| Check | Result |
|---|---|
| Backend on Python 3.12.13 | 493 passed with 29 warnings |
| Combined line and branch coverage | 85.89% across 9,766 statements and 2,960 branches, up from 82.72% |
| Portfolio API, conventional technical summary, indicators | 90.50%, 95.93%, 97.07% combined |
| Frontend | 229 Vitest cases passed, typecheck and zero-warning ESLint passed |
| Browser journeys | 71 passed, 7 skipped and 4 warnings with motion capture enabled |
| Python verification | Configured mypy passed on 85 files, Ruff and selected security rules passed |
| Production output | Two builds and a separate output directory agreed on 23 filenames and SHA256 hashes |
| Launcher | Python 3.12 Windows batch fresh install, missing RECORD recovery and repeat launch passed with an unchanged disposable ledger sentinel. Bash syntax checks passed for run.sh and the pre-commit hook |

The seven unexecuted cases need TRADELY_REAL_URL and a running populated market database. They cover BTC analytics, the indicator catalog, SuperView drawings, three browser engines and ALGO IndexedDB recovery. No populated endpoint was configured. TRADELY_MOTION_CAPTURE used an ignored directory for video, frames and screenshots. Hosted CI and the other operating systems have no new result for this unpublished tree. The hosted mypy command now uses the same configured scope as local verification.

## Browser investigation

[Run 49996665835](https://github.com/Ralware/Tradely/actions/runs/49996665835) had 11 successful jobs and a failed Browser journeys job. Its public annotations did not identify focus. In local Chromium the second page load reached document.readyState complete before the skip link mounted. The active element was BODY before Tab and BODY with an empty class afterward. The test now waits for the skip link and visible mobile trigger before real keyboard input and reports active tag, ID and class on failure. The failure preceded dialog opening. Existing native dialog focus, close, trigger restoration and resize expectations remain.

The earlier Open Long timeout did not recur locally. The recovery test now checks Live eligibility and the signed preview response separately before checking the enabled button and lost-response recovery. The historical cause remains unconfirmed. No rate limit or fixture isolation changes. A separate watchlist restart failure came from midnight test candles aging during market hours. The test now uses fixed fresh and stale reference times with the production freshness function.

## Implementation and security

- Consolidated job eligibility and cancellation, FIFO transaction reads, committed retry recovery and contiguous history window merging. Preserved rate limits, fixture isolation, API route separation and instrument repository boundaries.
- Validated persisted interval collections before bundle reads and refresh scheduling. Added provider loss, duplicate and rejected write, malformed backup, vacuum safety, discovery filtering, exact news mapping and completed 45-minute aggregation tests.
- Shared RSI and comparison calculations. Shared chart lookup uses exact timestamps for anchors and insertion points for ranges. Removed redundant result state from Backtesting and unified run and reopen cancellation. Consolidated SuperView replay reset, guarded corrupt preferences and simplified optional timeframe selection and canonical instrument acceptance.
- Detached optional snapshot listeners after settlement and quote visibility handlers and queued frames on last release. Removed six unused SVGs and the unreferenced QuoteBadge wrapper. The older analysis service still has regression test consumers. PreparedSnapshot retains an open payload type with runtime validation. News candidate fallback still catches broad resolver failures.
- Pin generated CSS to LF after identifying a checkout-only mismatch in three files. Verified byte equality against the separate build after normalization. No dependency changes.
- Keep backup directories private despite the historical git target name. Checked ignore behavior for credentials, virtual environments, secondary backups, nested research outputs, databases and spreadsheet exports. No tracked path matched current ignores. Secret and backup guards passed. Strict hashed pip-audit and npm audit found no known vulnerabilities. Historical exposure and credential rotation guidance below remains applicable.

## Financial and performance evidence

Financial hash comparisons matched the original schema, indicator output, backtest and long/short finalization fixtures. Sorted complete backtest results matched in every pair. On the same Windows interpreter and dependencies, two persistent processes alternated AB and BA with two warmup pairs and 12 measured pairs per size. Compared 35f3e55 with d58a253 and then with the working tree. Used hourly UTC crypto bars from 2019 with open and close 100 + sin(i/10) + i/1000, high and low one unit either side, volume 1000 + i mod 123, default trend breakout and zero cost. Indicator computation was timed separately.

The conventional technical summary also matched d58a253 in 3,000 seeded comparisons covering missing and malformed inputs, equal thresholds and directional readings. The table reports backtest medians in milliseconds for separate runs. Each comparison uses its own original worker.

| Bars | Original to d58 | Original to initial local | Original to final local | Final SD original / local |
|---:|---:|---:|---:|---:|
| 10,000 | 177.57 to 167.44 | 241.83 to 242.71 | 178.29 to 169.48 | 31.75 / 31.87 |
| 20,000 | 279.97 to 290.28 | 276.62 to 305.53 | 307.42 to 360.20 | 86.79 / 146.12 |
| 50,000 | 809.98 to 848.84 | 624.74 to 611.84 | 1030.01 to 969.38 | 746.24 / 608.86 |

The reported 22.67% slowdown at 10,000 bars did not recur. The final median decreased 4.94%. The 20,000-bar result was slower in all three comparisons in the table and has substantial variance. The initial local run overlapped a build. The final 20,000-bar indicator-only median decreased from 117.47 to 114.18 ms. Do not infer a stable speedup or assign the variance to an individual code change.

A fourth alternating run recorded process CPU time alongside elapsed time. At 10,000 bars median CPU time was 218.75 ms for both, with elapsed medians of 223.45 and 211.66 ms. At 20,000 bars CPU medians were 500.00 and 437.50 ms and elapsed medians were 517.50 and 444.12 ms. This reversed the earlier 20,000-bar difference. The backtest loop diff from the original is limited to a trailing-distance null guard, local naming and explicit time units. These data do not establish a repeatable regression.

The final Chromium fixture with 10,000 bars measured 659 ms cold, 334 ms cached navigation and 11,727 ms for playback. Heap was 22.3 MiB before, 72.2 before collection and 24.4 at the end. The median of 30 local health requests was 3.32 ms. Import to first in-process health response took 4.05, 2.39 and 2.34 seconds in fresh processes with market workers disabled. Launcher installation and external provider latency are excluded.

The final 200-step chart benchmark at 10,000 bars measured 62.3 ms initial ingest, 87.8 ms initial paint and 77.4 ms cached paint. Median and p95 replay step times were 0.2 and 0.4 ms. At 50,000 bars those step times were 1.2 and 1.7 ms. Both runs began and ended with seven canvases.

---

# Historical checkpoint at d58a253

The following sections preserve the previous audit. Counts, pending work and publication notes describe that revision only.

## Executive summary

The three CI failures were reproduced and fixed locally. All 438 backend tests pass. The configured Python type check went from 95 errors to zero, and the warning count fell from 1,145 to 29. This is partial work. **421 paths still await individual review.** Other rows identify targeted changes where full review remains outstanding. Publication and complete acceptance remain open.

## Git branch verification

The checkout at D:/Tradely started on repository-cleanup at 1b6a022a5a7864053b12bbcdb2a0c7e7748cd80e. The existing main and fetched origin/main both pointed to 35f3e55d0bd944c0f434dc8f26b272674c87ce5c at https://github.com/Ralware/Tradely.git. Only README differed between the tips. Switching to main carried four unstaged edits and two untracked verification files. The fast-forward check required no update. All implementation in this pass took place on main, tracking origin/main. A final fetch confirmed zero divergence from origin/main. git diff --check passed. No branches were created, no other branch was updated and nothing was staged, committed or pushed.

The inherited edits removed a redundant hashlib import and a chart color, and corrected the full-refresh promotion collision in AnalyticsPrecompute with a regression test. That last change is a pre-existing behavior fix. The current report and ledger supersede the earlier checkpoint. Its original copies remain locally under the ignored .work/main-review directory.

## Repository statistics

| Metric | Original | Working tree |
|---|---:|---:|
| Present files including new files | 502 | 513 |
| Handwritten application files | 235 | 243 |
| Test files | 82 | 83 |
| Backend application files | 78 | 85 |
| Frontend source files including tests | 201 | 203 |
| Documentation and evidence under docs | 112 | 114 |
| Production assets | 23 | 23 |
| Production bytes with LF normalization | 1,192,366 | 1,192,357 |
| Python code / blank / comment lines | 25,864 / 3,378 / 346 | 26,063 / 3,414 / 338 |
| TypeScript code / blank / comment lines | 13,375 / 1,239 / 200 | 13,411 / 1,244 / 201 |
| TSX code / blank / comment lines | 10,646 / 600 / 71 | 10,621 / 596 / 71 |
| CSS code / blank / comment lines | 1,557 / 130 / 0 | 1,557 / 130 / 0 |
| Repeated ten-line windows | 77 | 77 |
| Direct runtime dependencies, Python / frontend | 11 / 4 | 11 / 4 |
| Configured mypy errors | 95 | 0 |

Line estimates include tests and tools, exclude generated assets and treat lines starting with #, // or /* as comments. Repetition counts overlapping trimmed nonblank windows beyond the first occurrence. The largest original modules were database.py (1,281), analytics_precompute.py (1,063) and routes.py (957). The current leaders are analytics_precompute.py (1,034), PriceChart.tsx (917) and database.py (855). The 371-line backtest function still warrants review. Its approximate decision score rose from 109 to 110 with explicit missing-distance narrowing. This AST count includes branches, loops, exception handlers, ternaries and boolean expressions. Formal cyclomatic and frontend nesting analysis remain open.

## File-level review completion and change inventory

The [ledger](CODE_CLEANUP_FILE_INVENTORY.csv) is the path-by-path inventory of all 502 original and 24 added paths. It includes 13 obsolete Vite bundles removed during regeneration. Of 526 rows, 440 are retained, 49 updated, 24 added and 13 removed. The Git index still contains 502 files. The working tree has 62 tracked changes and 24 untracked paths.

Review statuses cover 9 reviewed without changes, 23 cleaned, 36 refactored, 23 regenerated, 13 safely removed, 1 intentionally retained and 421 pending. No rows are classified as consolidated, renamed or blocked. Targeted work is recorded separately from full review in remaining_concerns. Consumer lists include static import matches and may omit dynamic and indirect consumers. Unchanged files were not given review credit for passing automated checks.

## Main branch CI failure resolution

[Run 49816638377](https://github.com/Ralware/Tradely/actions/runs/49816638377) was the latest main run at the initial check and failed. A normal local run reproduced HTTP 429 and missing success fields in two tests. Holding the middleware clock fixed across the API, backup, instruments, market overhaul and portfolio suites reproduced all three failures with 137 passes.

- test_algousdt_hedge_mode_accounts_and_quote_subscription_are_independent
- test_decimal_input_and_legacy_retry_fingerprint_are_preserved
- test_manual_recorded_price_uses_signed_preview_and_never_requests_a_quote

The global middleware retained write history when fixtures replaced only the database and quote service. Each portfolio fixture now builds a fresh HTTP stack, database, resolver, market service and fake quotes. Successful payloads are checked before decoding. A regression sends concurrent batches through two stacks and verifies rejection after 120 writes in each. Existing clock and cancellation tests verify recovery after 60 seconds and independent stream capacity. The production app entry point, lifespan, security middleware and 120-write limit remain active. Hosted CI has not run against these changes.

## Architecture changes

- The API router now assembles health, precomputed analytics, market data, analysis and instrument news alongside existing groups. Registration order is preserved.
- InstrumentRepository shares the database connection factory and owns catalogue, aliases and watchlist access. Migrations keep their original connection. Database retains schema version 16 and atomic ledger operations.
- Snapshot serialization, checksums and record conversion moved to snapshot_codec.py. Analytics scheduling retains its existing worker model. Redundant stale checks were removed.
- Candle fetches share a window helper. Explicit duration units remove pandas warnings. Typed account fields, market identity, recognition status, strategy defaults and restore results clarify boundaries.
- PriceChart reuses one timestamp index across overlays, RSI, MACD and hover lookup. Tests preserve duplicates, ordering, invalid-sample handling and zero values. The API hook now handles ApiError through its Error base class.

## Financial and API verification

Compared a Git archive of the baseline backend with the current source using temporary databases. Sorted OpenAPI JSON had matching SHA-256 8fe593c81a5b2d08aa30476004ad907bbedd971017ccfb18c59128d9f130463e. The 10,000-hour benchmark indicator CSV and complete serialized backtest result matched. Synthetic long and short breakout results also matched in full, with one trade per finalized signal and zero when the signal candle was incomplete. Portfolio tests retain exact decimal, idempotency, signed preview, FIFO and hedge assertions. These checks do not cover every possible dataset, recorded replay timestamp or provider revision.

## Test results

Windows, Python 3.12.13 and Node 24.20.0. Local commands used the locked development and browser extras.

- uv sync --locked --extra dev --extra browser, Ruff over backend and scripts, unsafe-operation Ruff selection and mypy over 85 files passed.
- uv run --no-sync pytest --cov --cov-branch passed 438 tests including migration, integrity, backup and restore. The 29 warnings originate in FastAPI testclient and exchange_calendars. No warning filters were added.
- npm ci encountered a Windows lock from an active esbuild process. The clean install succeeded with copied manifests in a separate directory. npm install --no-save restored local dependencies. ESLint with zero warnings allowed, tsc, all 222 Vitest tests and production build passed. Two consecutive builds produced identical hashes for all 23 files.
- uv run --no-sync pytest frontend/tests/browser -ra finished with 70 passed, 8 skipped and 4 dependency warnings. Seven cases require a live market database and one requires opt-in motion capture. Two earlier full runs timed out waiting for Open Long in test_portfolio_recovers_after_losing_commit_response_and_reloading. All four portfolio cases passed in isolation. The full suite then passed with diagnostic logging and again without it. No assertions or timeouts changed. The cause remains unresolved.
- The disposable Windows launcher passed fresh installation, missing RECORD recovery, subsequent reuse and financial sentinel preservation. Linux, macOS and other Python versions remain unverified.
- A local Markdown inline link scan found no missing paths. It excluded anchors and external URLs.

| Backend coverage | Lines | Branches | Combined |
|---|---:|---:|---:|
| Overall | 85.90% | 72.29% | 82.72% |
| Backtest service | 99.24% | 95.74% | 98.32% |
| Execution service | 100% | 100% | 100% |
| Portfolio service | 98.29% | 93.24% | 97.27% |
| Portfolio API | 79.93% | 71.43% | 78.17% |
| Indicators | 92.97% | 76.00% | 89.36% |

The audited hosted combined baseline was 82.05%. The preferred 85% overall target remains open.

## Performance

Five timed samples after warmup with scripts/benchmark_research.py on the same machine, baseline archive then working tree. Times are medians in milliseconds.

| Bars | Indicators before | After | Backtest before | After |
|---:|---:|---:|---:|---:|
| 10,000 | 54.66 | 58.01 | 133.87 | 164.21 |
| 20,000 | 89.88 | 88.97 | 232.24 | 247.84 |
| 50,000 | 187.14 | 197.99 | 563.90 | 569.05 |

The 10,000-bar backtest was 23% slower in this pair with 40.3 ms sample deviation after versus 1.75 ms before. Other runs varied substantially under concurrent load. A reverse-order six-sample pair measured 333.24 ms before and 304.63 ms after for 10,000 bars and 981.22 versus 1,195.21 ms for 50,000 bars. No consistent cause was established. Performance equivalence remains unconfirmed.

The Chromium chart engine benchmark used 200 steps. For 1k / 10k / 50k bars initial paints measured 160.3 / 84.5 / 277.2 ms, cached paints 36.4 / 84.6 / 268 ms and step p95 0.3 / 0.5 / 1.3 ms. Canvas teardown checks passed. These are final-only measurements. Full SuperView navigation, API latency, startup and memory comparisons remain open.

## Ignore rules

Removed retired bridge, vendor, download and legacy research paths. Consolidated duplicate dependency, test and database patterns. Root capture directories stay local while documentation screenshots can be tracked. Historical browser captures remain protected. All 28 path checks passed, no tracked files matched ignore rules and no additional untracked files appeared.

## Security review

The index secret and backup guards passed. The same text and financial-content checks also found no matches across 513 working-tree files including untracked project paths. pip-audit with hashed requirements and npm audit found no known vulnerabilities. The [historical exposure](../security/README.md) remains a separate critical owner decision. Restrict access to affected history and copies, privately review credentials and rotate or revoke any exposed keys and sessions. History remediation requires separate authorization. No history, visibility, remote settings or user financial data were changed.

## Remaining technical debt and publication

Complete pending source and documentation reviews, trace dynamic consumers, investigate the browser intermittency and benchmark variance, and extend portfolio API branch coverage. The chart lifecycle, replay, context, research workspace, provider recovery and database concurrency audits remain partial. Verify hosted CI after authorized publication.

Suggested commit order is fixture isolation, backend typing and warnings, API and persistence separation, frontend hook cleanup, chart indexing and generated assets, compatibility tests, then verification documentation. Review the inherited analytics correction separately. No dependency change is required. Use only an ordinary authorized push to origin main after review.
