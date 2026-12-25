# Tradely remediation baseline

## Repository and environment

The starting working tree on `main` was clean. After fetching and pruning `origin`, local and remote main both resolved to `057d8629def463dc5a49d2fa3966e34aa9c9f3ad` with zero commits on either side. The only advertised branch was `main`. The checkout contained 589 tracked paths. The application database, environment, portable backups and browser state were outside the Git index. Tests and benchmarks used disposable data.

Local verification ran on Windows 11 Pro 10.0.26300, an Intel Core i7-1185G7 with eight logical CPUs and 16,872,693,760 bytes of installed physical memory. The toolchain used Python 3.12.13, uv 0.11.9, FastAPI 0.165.0, SQLite 3.50.4, Pandas 2.3.3, NumPy 2.5.5, Node.js 24.20.0, npm 11.19.0 and Playwright 1.65.2 with Chromium. The [file inventory](FILE_REVIEW_INVENTORY.csv) records the source and distribution categories and review depth.

## Starting verification

| Check | Reproduced result |
| --- | --- |
| Backend pytest with branch coverage | 569 passed. The detached baseline rerun measured 85.50% branch-inclusive coverage at two-decimal precision. |
| Frontend Vitest | 240 passed across 41 files. |
| ESLint and TypeScript | Both passed. |
| Browser suite | 89 passed, 1 failed, 8 skipped. The opt-in real-data and capture suites account for the skips. |
| Current-index guards | Secret scan passed. Zero portable backup files in the index. |
| Hosted main | 11 of 12 jobs passed. Browser journeys failed. [CI run](https://github.com/Ralware/Tradely/actions/runs/51747608176) |

`test_venue_rules_are_explicit_and_timeframe_drafts_are_independent` executed a valid zero-cost venue backtest. Its trade-ledger disclosure was absent, so the test could not inspect the saved venue assumptions. The focused-layout test expected those controls to be absent altogether. Detailed statistics and the study form were also missing from the workspace. Stale result detection compared only the instrument, interval, strategy and variant alongside job state. Capital, risk, parameter and cost edits could leave the earlier result labeled as current.

## Backtest pipeline measurements

Run `uv run --no-sync python scripts/benchmark_backtest_pipeline.py --sizes 10000 50000 100000 --repeats 3`. The driver uses deterministic 1H fixtures, three timed samples per row and disposable SQLite and archive files. It measures a cold simulation cache and exact warm cache hits. Each cell contains median / P95 milliseconds. Small sample sizes and concurrent test activity limit comparison with the earlier [Phase II benchmarks](BACKTESTING_PHASE_II.md#performance).

| Candles | Fixture | Trades | SQLite range read | Cold simulation | Warm lookup | Archive write | Reopen |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10,000 | Low | 0 | 105.17 / 110.91 | 224.88 / 268.39 | 0.01 / 0.03 | 204.10 / 214.50 | 88.09 / 96.64 |
| 10,000 | High | 209 | 76.74 / 77.92 | 261.10 / 304.72 | 0.01 / 0.01 | 124.59 / 185.33 | 60.42 / 60.95 |
| 50,000 | Low | 0 | 297.22 / 325.98 | 526.16 / 617.29 | 0.01 / 0.01 | 576.76 / 582.95 | 200.46 / 239.60 |
| 50,000 | High | 1,042 | 224.28 / 245.95 | 720.01 / 745.84 | 0.01 / 0.01 | 442.45 / 703.39 | 217.96 / 240.40 |
| 100,000 | Low | 0 | 628.18 / 654.40 | 1,054.59 / 1,190.80 | 0.01 / 0.01 | 1,427.82 / 1,760.47 | 569.02 / 685.58 |
| 100,000 | High | 2,083 | 677.52 / 972.57 | 1,798.76 / 1,890.86 | 0.00 / 0.01 | 1,164.51 / 1,666.24 | 808.71 / 902.95 |

Peak process working set was 339,599,360 bytes. Provider request count was zero. These timings exclude the HTTP worker, queue wait and browser rendering.

## Workspace load

`scripts/benchmark_workspaces.py before` also ran from a detached checkout of the starting commit. It used a disposable empty watchlist and isolated browser contexts. The first HTTP-ready startup took 4,308 ms. Three restarts measured 3,297 / 3,769 ms median/P95. An empty Watchlist first load measured 282 / 409 ms after seven cold loads and 83 / 105 ms after seven warm reloads. A further 20 samples per endpoint measured 6.79 / 8.01 ms for the empty watchlist and 3.48 / 4.32 ms for the BTCUSDT search. The driver uses the nearest-rank P95. These samples do not represent populated chart, analytics or watchlist refresh workloads.
