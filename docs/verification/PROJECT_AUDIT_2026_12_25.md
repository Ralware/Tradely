# Tradely project audit

The audit ran on December 25, 2026 against the working tree based on `09073565d0d2b678b7d3a6e7f23416e5f5d22143`, including the Phase II backtesting and interval changes. Tests that write data used disposable databases and workspace directories. The audit opened the local database read-only for integrity checks and public market-data seeding. It validated the saved experiment manifests without writing to their archive.

## Findings

### High · Earlier configuration and data are still reachable in Git history

A metadata-only scan confirmed that historical environment configuration, SQLite files and portable backups remain reachable. The earlier security assessment records the affected file classes and prior exposure findings. The current working tree passed the secret and backup guards using a temporary Git index. The hosting API denied the audit's metadata request, so current visibility and branch rules could not be verified. No credential, hosting or history changes were made. [Prior security assessment](SECURITY_REMEDIATION.md)

### Fixed · Analytics refresh could reuse a damaged snapshot

Refresh compared the cached snapshot's candle revision before deciding whether to reuse it. A truncated gzip payload stopped refresh. A decodable snapshot with valid checksum and missing indicator data incorrectly counted as a cache hit. Both failures were reproduced with a disposable database. Refresh now uses the same completeness and provenance checks as snapshot reads and recomputes when there is no compatible, complete snapshot. The codec bounds decoded JSON to 128 MiB, applies the same limit to newly stored snapshots, and handles damaged compressed payloads as validation errors. Regression coverage includes both refresh failures and the codec limit. All 223 snapshots in the local database passed gzip and checksum verification within the new limit. The largest decoded snapshot was 22.3 MiB.

### Fixed · Python 3.11 could reject integer lot steps in dated backtest rules

The dated-constraints test reproduced an `AttributeError` when a copied venue rule carried an integer lot step. Python 3.11 lacks `int.is_integer()`. The validator now checks the step through the same floating-point representation as the model field.

## Verification

| Area | Verified behavior |
| --- | --- |
| Backend suite | 567 tests passed on each of Python 3.11, 3.12, 3.13 and 3.14 on Windows. The final Python 3.12 run reached 85.22% branch-inclusive coverage against a 75% threshold. |
| Browser suite | 86 fixture-based journeys passed, including motion capture. Seven opt-in journeys passed in a separate live-data run using Chrome, Edge and Firefox. |
| Backtesting and research | Calendar and coverage validation, signal and fill timing, sizing and costs, job lifecycle, saved results and offline reproduction, studies, and browser workflows. The live interval matrix includes strict 1D and the four other supported intervals for BTCUSDT, ETHUSDT and ALGOUSDT. See the [interval verification](BACKTEST_INTERVAL_FOLLOWUP.md) for equity, NSE and historical Binance cases. |
| Portfolio and persistence | Transaction preview and confirmation, ledger accounting, migration, backups and restoration, and destructive-operation isolation in tests. The local database passed `PRAGMA integrity_check` and had zero foreign-key violations at schema version 16. It contained 1,243,829 candle rows across 128 series. All 17 saved experiment manifests reopened and passed applicable checks on checksums and referenced data. |
| Analytics, SuperView and market data | Snapshot generation, publication and recovery, provider routing, chart navigation, comparison, derivative statistics, seasonality, indicator controls, drawings, replay and browser-cache migration. Live-browser tests used a disposable loopback server seeded with 1,034,140 public candle records. Separate live provider contracts passed for Binance Spot, Binance perpetual statistics and Yahoo Finance equities. |
| Frontend production assets | ESLint and TypeScript passed. Vitest passed 240 tests across 41 files. The generated indicator schema matched the checked-in schema. A clean install and build on Node 22 matched the working-tree asset bundle byte for byte across 29 files. The Node 24 build also matched. |
| Static checks and dependency integrity | Ruff, the CI Ruff security rule selection, and mypy (93 modules) passed. The uv lockfile was current and its hashed runtime export matched the launcher requirements byte for byte. The strict Python audit and npm audit reported zero known vulnerabilities for the scanned dependencies. Secret, backup and Git whitespace checks passed. |
| Launcher and recovery | Both `run.bat` and `run.sh` passed a clean hashed install, recovery from a deliberately damaged package installation, and startup with the recovered dependencies reused. The disposable financial sentinel stayed byte-for-byte intact. The shell launcher ran under Git Bash on Windows and passed `bash -n`. |
| Performance | The CI workload completed at 10,000, 20,000 and 50,000 candles. The 50,000-candle backtest median was 828 ms and its 95th percentile was 991 ms on this machine with other tests running. |

## Limits

Native Linux and macOS, hosted CI checks, and current hosting rules are outside the results of this local run. The backtesting API and instrument resolver each reached 53% branch coverage. Strict equity backtests still require complete provider history and a verified session calendar. The interval report records which AAPL ranges lack provider data and which NSE checks use an estimated calendar. The run recorded deprecation warnings for the FastAPI test client, Pandas calendar operations and ESLint, plus an npm install-script policy warning for esbuild.

Detailed run logs and coverage XML are under the ignored local directory `.work/project-audit/`.
