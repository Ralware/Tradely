# Main branch cleanup checkpoint, 17 December 2026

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
