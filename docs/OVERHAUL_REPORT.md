# Tradely engineering overhaul report

## Engineering audit scope

The pass started at `c0f5239` with an existing working-tree change for chart indicators and preferences. The work covered the loopback HTTP boundary, Git history and guards, CI and dependency resolution, live quote eligibility, portfolio marks, prepared analytics and browser caches, backtest risk sampling, the production frontend build, and launchers. The existing indicator work was retained and exercised through the browser and backup suites.

## Implementation checklist

The checklist records results and open work against the directive, including the follow-ups on sign-in and browser-native controls. [Implementation checklist](IMPLEMENTATION_CHECKLIST.md)

## Root-cause analysis

| Confirmed defect | Root cause | Change and verification |
| --- | --- | --- |
| Windows quote-age test flaked | The fixture used a quote exactly 60 seconds old and valuation read a second wall-clock value. The result depended on clock resolution. | Quote eligibility now uses an exclusive expiry. Tests inject an instant one microsecond before, at, and one microsecond after the boundary. |
| Git guards could miss staged sensitive content | Both guards enumerated index filenames but read working-tree content or sizes. Nested paths and intervening commits had gaps. | Read Git blobs and sizes directly, validate artifact paths and signatures, and scan introduced revisions in CI. A temporary-repository regression stages a credential-shaped fixture, changes the unstaged file, and then removes the staged content in a later commit. |
| Different portfolio consumers disagreed about a quote | Routes, the ledger, and the browser carried separate identity and expiry checks. The browser had a fallback 30-second rule. | A shared backend validator supplies exact prices, decision fields and expiry. The browser applies the backend-issued fields. |
| Portfolio totals lost small marks | Aggregation consumed rounded position display values. | Native-currency totals consume exact decimal values. A golden-value test captures P&L below display precision. |
| Browser memory retained old analytics indefinitely | Prepared data and metadata had unbounded maps and caches owned independent retention decisions. | The three payload caches share an LRU budget. Active snapshots stay pinned, manifests are bounded, storage rejects older revisions, and the last subscriber can cancel shared candle requests. |
| Daily risk samples crossed gaps | A direct change between adjacent rows treated missing sessions as if the interval were still one day. | Align daily data to UTC days or known equity sessions before calculating returns. Regression tests cover a crypto gap and a US exchange holiday followed by a missing session. |
| Indicator controls still invoked browser UI | Settings used native select, color and checkbox rendering and native title tooltips. | The options use Tradely’s listbox, the swatch opens app-rendered RGB sliders, and tooltips and validation render in the application. Chromium verified keyboard interaction, focus return and Escape inside the modal. |

## File inventory

- HTTP and accounting changes are in `backend/app/main.py`, `backend/app/core/local_access.py`, `backend/app/core/config.py`, `backend/app/core/database.py`, `backend/app/api/routes.py`, and `backend/app/services/{analytics_pages,backtest,portfolio,quotes}.py`.
- Browser changes are in `frontend/src/components/{analysis,common,portfolio}`, `frontend/src/services`, `frontend/src/utils/quoteQuality.ts`, `frontend/src/styles/index.css`, `frontend/vite.config.ts` and the generated `frontend/dist`. The existing routes manifest is now sourced from `frontend/public/manus-routes.json`.
- CI and packaging changes are in `.github/workflows/ci.yml`, `.gitattributes`, `.gitignore`, `pyproject.toml`, `uv.lock`, `requirements.txt`, `run.bat`, `run.sh` and `scripts`.
- Verification is in `backend/tests`, `frontend/src/services/*.test.ts`, `frontend/tests/browser/test_journeys.py` and `backend/benchmarks/benchmark_pipeline.py`. Use `git status --short --untracked-files=all` for the full working-tree inventory.
- Indicator calculations, chart integration, preferences schema and the associated backup changes were already in the working tree at the start. The new picker controls build on that implementation.

## Financial calculation verification

FIFO and independent LONG and SHORT positions continue to pass the ledger and browser journeys. Decimal reporting includes exact live prices, market value, realized and unrealized P&L and native-currency totals. INR, USD, and USDT remain separate. The compatibility return field and its explicit lifetime-opening-notional name share the same denominator. Exchange-specific constraints and cash-flow-based performance remain open. [Financial calculations](FINANCIAL_CALCULATIONS.md)

## Security and privacy assessment

The running app returns successful HTML and API responses without a sign-in challenge or application session cookie. The loopback peer, exact browser origin, 256 KiB request bound, write rate, concurrent API request limit and existing signed transaction checks still apply. Local processes can access the API. The current worktree passed both guards using a disposable Git index.

Six distinct portable archive blobs remain reachable from `origin/main`. Five contain both transaction and watchlist rows. The SQLite database, WAL and SHM paths and a root `.env` are also reachable. The inspected historical `.env` version lists an empty `TEJHQ_API_KEY`. Review any credentials from other copies and configuration histories privately. Current scanner findings were cleared by recognizing the vendored public anonymous sentinel and source-code references. Pattern detection and a limited history inspection cannot establish that every historical revision, binary archive, fork or clone is free from secrets. [Security policy](SECURITY.md)

## Database migration and compatibility

The pre-existing working-tree migration from schema 12 to 13 adds an indicator-preferences table. Browser and backend tests exercised preference persistence and backup round trips on disposable databases. Legacy backups can omit preferences. Quote snapshot ordering is checked inside the SQLite write transaction and introduces no new schema change. The active database was used for a normal application restart. All test and benchmark writes used isolated databases.

## Provider reliability assessment

The bridge’s tests cover loopback startup, overload, queue timeout, a reserved quote slot, queued disconnects, shared subscriptions, ordering and reconnect. A bridge health request reports active work and queue depth. Started vendored operations still use provider timeouts. The backend limits in-memory quote, failure and trading-rule entries and validates the bridge origin as loopback. Actual upstream entitlements, sustained provider throughput, alternative licensed equity feeds and verified exchange filters remain open.

## Backtesting correctness

Regression coverage includes closed-bar signals, next-open execution, gap-through-stop handling, one fee per side, long and short accounting, warm-up boundaries and daily return alignment. Added annualized volatility, payoff ratio, recovery factor, maximum drawdown bars, and win and loss streaks. Thin liquidity, verified venue execution filters, historical funding and borrow remain outside the execution model. [Backtesting methodology](BACKTESTING_METHODOLOGY.md)

## Before-and-after performance

On Windows 11 with an Intel Core i7-1185G7 and 16 GiB RAM, the synthetic 20,000-candle complete snapshot was about 5.64 MB gzip. A 500-candle page plus the corresponding 500 rows for SMA and RSI totalled 20.7 KB gzip. The page still decodes the stored snapshot. The comparison measures payloads for different retrieval scopes. The ordinary chart continues to load complete snapshots. The final offline 20,000-bar backtest sample was 719 ms, including local calculation and excluding the provider. Machine load varied between runs. [Benchmarks and methodology](PERFORMANCE_BENCHMARKS.md)

## Automated test results

| Check | Local result |
| --- | --- |
| Windows backend on Python 3.12.13 from the lockfile | 324 passed, with 78% line coverage |
| Frontend unit tests | 168 passed |
| Chromium browser journeys | 27 passed |
| TradingView bridge | 7 passed |
| Ruff and TypeScript | Passed |
| Production bundle | Clean Windows frontend and vendor installations and builds passed. Node 22 and Node 24 frontend outputs matched byte for byte across 16 files |
| Git guards, exported Python requirements, and Bash syntax | Passed |

The latest of six visible hosted runs failed in Windows backend tests at the quote-expiry boundary. The other five failed in the repository guard, backend lint and frontend test or typecheck steps. The hosted runs predate this working tree. [Latest hosted run](https://github.com/Ralware/Tradely/actions/runs/46299199357) · [Workflow history](https://github.com/Ralware/Tradely/actions/workflows/ci.yml)

## Dependency audit

The hashed Python export resolved from `uv.lock`. Strict `pip-audit` found no known vulnerabilities in the launcher and full development/browser dependency sets at verification time. The frontend and vendored TradingView npm lock audits reported zero known vulnerabilities. The locked pandas 2.3.3, NumPy 2.5.5 and exchange-calendars combination still emits warnings about NumPy’s generic timedelta unit. The warnings are retained in test output. A compatibility upgrade and a fresh independent license inventory remain open.

## Visual regression

Compared the initial working-tree build with the current build using Chromium and the same disposable backend. The Watchlist, Analytics, Portfolio, Backtesting and News route shells were captured at 1280×850 and 390×844. Eight views matched exactly. Desktop News differed by six pixels and mobile Portfolio differed by 15 pixels. Browser journeys additionally covered eight viewport widths, populated charts, Portfolio workflows and app-rendered controls.

## Outstanding limitations

The remainder includes append-only financial corrections, verified exchange execution constraints, provider priority and broader coverage, historical portfolio valuation and returns, research jobs, risk, alerts and the screener, journal, new news workflows, backup encryption and long-session profiling. Hosted and cross-platform execution remain to be verified. The [implementation checklist](IMPLEMENTATION_CHECKLIST.md) lists the remaining items by directive.

## Owner-required security remediation

1. Preserve a verified, private copy of the current active database and portable backups. Keep the affected historical path inventory private.
2. Review historical environment keys and provider-session configuration privately. The inspected `TEJHQ_API_KEY` entry was empty. Rotate or revoke any populated `TEJHQ_API_KEY`, `TRADINGVIEW_SESSION`, `TRADINGVIEW_SIGNATURE`, or other credential confirmed exposed in branches, forks, archives or logs. Ask the provider to invalidate affected sessions where applicable.
3. With owner approval, enumerate all public refs, tags and pull requests, then prepare a history purge in a separate private mirror. Include all affected backup, SQLite and sidecar, environment and generated fixture paths. Re-run the path and secret scans against the proposed mirror and confirm a clean checkout can still build.
4. Schedule the approved push and collaborator re-clones. Request cached-reference and pull-request cleanup from GitHub. Previously downloaded copies can persist.
5. Enable branch protection and require the repository guards, backend matrix, frontend build, bridge checks and browser journeys before merging.

## Technical documentation

The README covers the launchers, port, lockfile and development workflow. The domain documentation covers the [quote contract](MARKET_DATA_QUALITY.md), [portfolio precision](FINANCIAL_CALCULATIONS.md), [backtesting](BACKTESTING_METHODOLOGY.md), [benchmarks](PERFORMANCE_BENCHMARKS.md), and [local security](SECURITY.md). The previous audit remains a record of its own baseline.

## Release readiness

The login-free application and custom controls were verified locally on Windows. The wider overhaul is partial. Release readiness for the full directive still depends on hosted platform verification, owner remediation of public-history exposure and the remaining financial and data requirements.
