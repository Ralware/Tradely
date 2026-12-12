<p align="center">
  <img src="frontend/logo.png" alt="Tradely logo" width="76" />
</p>

<h1 align="center">Tradely</h1>
<p align="center"><strong>Local-first quantitative market research, technical analysis and portfolio tracking.</strong></p>
<p align="center">Indian equities · International equities · Cryptocurrency</p>

<p align="center">
  <a href="https://github.com/Ralware/Tradely/actions/workflows/ci.yml"><img src="https://github.com/Ralware/Tradely/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <img src="https://img.shields.io/badge/Python-3.11–3.14-3776AB?logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/React-19-149ECA?logo=react&logoColor=white" alt="React" />
  <img src="https://img.shields.io/badge/TypeScript-5.9-3178C6?logo=typescript&logoColor=white" alt="TypeScript" />
  <img src="https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/SQLite-local%20storage-003B57?logo=sqlite&logoColor=white" alt="SQLite" />
</p>

---

## Overview

Tradely is a private, single-user research terminal for monitoring markets, analysing price action, recording long and short exposures, and backtesting quantitative trading strategies. It combines a React interface with a Python financial engine, a SQLite market history store, the public Binance Spot API and Yahoo Finance.

The application runs on your own computer. Market data and financial news require internet access, but the transaction ledger, watchlist and prepared analytics are stored locally. No brokerage connection, real order execution, automated trading, spot borrowing or AI-generated predictions are provided. Portfolio entries are manual research records, not exchange fills.

## Contents

- [Features](#features)
- [Supported markets](#supported-markets)
- [Quick start](#quick-start)
- [Architecture](#architecture)
- [Market data and freshness](#market-data-and-freshness)
- [Portfolio accounting](#portfolio-accounting)
- [Technical analysis and backtesting](#technical-analysis-and-backtesting)
- [Storage and backups](#storage-and-backups)
- [Configuration](#configuration)
- [API reference](#api-reference)
- [Development and testing](#development-and-testing)
- [Security and limitations](#security-and-limitations)
- [Attribution](#attribution)

## Features

| Module | Capabilities |
| --- | --- |
| **Watchlist** | Instrument search, saved instruments, batched quotes, sparklines and background preparation of analytics. |
| **SuperView** | Full-height charting, Smart Money Concepts, SuperTrend, Squeeze Momentum and completed-bar replay. See the [SuperView architecture](docs/SUPERVIEW_ARCHITECTURE.md). |
| **Analysis** | Interactive OHLCV charts, timeframe selection, indicator overlays, oscillators, technical ratings and data provenance. |
| **Portfolio** | Amount-based long and short entries, partial/full closing, FIFO lot accounting, fees, transaction history and native-currency performance. |
| **Backtesting** | Configurable Trend + Donchian Breakout simulation, long-only, short-only and long/short modes, equity curves and performance statistics. |
| **News** | Yahoo Finance instrument-related articles, watchlist refresh, search, date filtering and local news caching. |
| **Data management** | Durable analytics jobs, prepared snapshots, IndexedDB hydration, database migrations, local backups and restoration. |

### Supported markets

| Market | Accounting currency | Example instrument | Canonical identity |
| --- | --- | --- | --- |
| Indian equities | INR | Reliance Industries | `india:NSE:RELIANCE` |
| International equities | USD | Apple | `global:NASDAQ:AAPL` |
| Cryptocurrency | USDT | Bitcoin / Tether | `crypto:BINANCE:BTCUSDT` |

These are examples, not an exhaustive exchange or symbol list. Instrument support depends on the resolver, provider capabilities and data availability. The portfolio accepts verified instruments denominated in INR, USD or USDT; other denominations are not silently converted.

## Quick start

### Prerequisites

- Python **3.11–3.14**, with virtual environment support. The launcher prefers **3.12**.
- Node.js **22.12+** with npm.
- Git and an internet connection for first-time installation and market data.

Clone the repository:

```bash
git clone https://github.com/Ralware/Tradely.git
cd Tradely
```

### Windows

From Command Prompt or PowerShell in the project directory:

```powershell
.\run.bat
```

The launcher verifies both dependency environments, then starts or reuses the loopback API and frontend for this checkout. A healthy repeat launch skips installation. Both launchers accept `--bootstrap-only` and `--smoke`. See [Startup recovery](docs/STARTUP_RECOVERY.md) and [Dependency management](docs/DEPENDENCY_MANAGEMENT.md).

Open **http://localhost:5173**. Tradely opens directly on this computer. FastAPI listens on port **8001**.

### Linux / macOS

```bash
chmod +x run.sh
./run.sh
```

Open **http://localhost:5173**. The shell launcher uses the same backend port as Windows.

| Service | Address |
| --- | --- |
| React development UI | `http://localhost:5173` |
| FastAPI | `http://127.0.0.1:8001` |

FastAPI interactive documentation is available at `/docs` on the corresponding backend address; `/api/health` is the application health endpoint.

### Manual setup

Run these commands from the repository root. On Windows, use `py -3.12 -m venv .venv` if `python3` is unavailable, and activate with `.venv\Scripts\Activate.ps1` in PowerShell.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r requirements.txt
# Create .env only if it does not already exist.
[ -f .env ] || cp .env.example .env

cd frontend
npm ci
cd ..
```

Start the following in two separate terminals, each from the repository root. Activate the virtual environment in the backend terminal.

```bash
# Terminal 1 — FastAPI (matches Vite's default proxy)
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8001 --no-proxy-headers --no-access-log
```

```bash
# Terminal 2 — React
cd frontend
npm run dev
```

PowerShell users can create a missing configuration with `if (!(Test-Path .env)) { Copy-Item .env.example .env }`.

### Local production build

```bash
cd frontend
npm run build
cd ..
```

FastAPI serves `frontend/dist/` at its root URL and handles client-side route fallbacks. A separate Vite development server is not required in this mode. Rebuild generated assets after changing source code.

## Architecture

Tradely is a local application with separate market-data adapters. FastAPI owns application business logic; React handles interaction and presentation. SQLite is the persistent source of truth for the ledger and watchlist, while browser caches are disposable accelerators.

```mermaid
flowchart TB
    UI[React / TypeScript UI]
    IDB[(IndexedDB and memory cache)]
    API[FastAPI REST and SSE]
    RES[Instrument resolver]
    MKT[Market and quote services]
    ANA[Analytics and background workers]
    PORT[FIFO portfolio engine]
    BT[Backtest engine]
    NEWS[News service]
    BACKUP[Backup manager]
    DB[(SQLite)]
    BIN[Binance Spot REST and WebSocket]
    YF[Yahoo Finance]
    LOCAL[(Local backup files)]
    UI <--> IDB
    UI <-->|JSON / SSE| API
    API --> RES & MKT & ANA & PORT & BT & NEWS & BACKUP
    RES --> MKT
    RES --> DB
    ANA --> MKT
    ANA --> DB
    BT --> MKT
    PORT --> MKT
    PORT --> DB
    MKT --> DB
    MKT --> BIN & YF
    NEWS --> YF
    NEWS --> DB
    BACKUP --> DB
    BACKUP --> LOCAL
```

### Technology stack

| Layer | Implementation |
| --- | --- |
| Frontend | React 19, TypeScript 5.9, React Router 7, Vite 7, Tailwind CSS 3 |
| Charting | Lightweight Charts 5 |
| Backend | Python, FastAPI, Uvicorn, Pydantic |
| Numerical computation | NumPy, Pandas, Python `Decimal` for accounting |
| Database | SQLite with WAL, migrations and revision-based ledger caching |
| Market data | Binance Spot public REST and WebSocket for crypto, Yahoo Finance through pinned yfinance for equities |
| News | Yahoo Finance provider |
| Transport | HTTP/JSON, Server-Sent Events (SSE) |
| Caching | Browser memory, IndexedDB analytics, backend memory and SQLite candle ranges |
| Testing / CI | Pytest, Ruff, Vitest, Playwright browser tests, GitHub Actions |

### Repository structure

```text
Tradely/
├── backend/
│   ├── app/
│   │   ├── api/          # Core, news and backup HTTP routes
│   │   ├── core/         # Config, database, models, access and trading rules
│   │   ├── instruments/  # Catalogue, canonical identity and resolution
│   │   ├── providers/    # Binance, Yahoo Finance and archived adapter
│   │   ├── services/     # Quotes, market data, analytics, portfolio, backtests, news
│   │   ├── backup/       # Portable backup creation, verification and restore
│   │   └── main.py       # FastAPI entry point and application lifecycle
│   ├── benchmarks/
│   ├── docs/
│   └── tests/
├── frontend/
│   ├── src/
│   │   ├── pages/        # Watchlist, Analysis, Portfolio, Backtesting, News
│   │   ├── components/   # Charts, tables, forms and shared UI
│   │   ├── contexts/     # Selected instrument state
│   │   ├── hooks/        # API, quote and watchlist hooks
│   │   ├── services/     # API clients, quote hub and snapshot hydration
│   │   ├── types/        # TypeScript API contracts
│   │   └── utils/        # Formatting, timeframes and quote quality
│   ├── tests/browser/
│   └── dist/             # Production bundle
├── tradingview-bridge/   # Archived bridge
├── TradingView-API/      # Archived TypeScript vendor library
├── data/                # Local database and backups (ignored by Git)
├── scripts/             # Secret and backup tracking guards
├── .github/workflows/    # CI
├── .env.example
├── pyproject.toml
├── requirements.txt
├── run.bat
└── run.sh
```

### Application lifecycle and analytics

On startup the backend initialises or migrates SQLite, loads the instrument catalogue, performs configured maintenance and backups, registers watchlist analytics jobs and starts analytics/news workers. On graceful shutdown it stops workers, checkpoints the database if configured, performs a configured backup and closes provider connections.

Adding an instrument to the watchlist queues its supported default timeframes. The defaults are 1H, 2H, 4H, 1D, 1W and 1M in that order, with 1D selected for a new chart. Add Interval opens supported extras on demand. Workers claim durable SQLite jobs, validate candles and publish checksummed snapshots. The browser validates cached snapshots against the backend dataset identity before reusing them.

## Market data and freshness

Crypto resolves to Binance Spot. Indian and international equities resolve to Yahoo Finance. Default watchlist synchronization runs with the backend, and prepared analytics and backtests share confirmed SQLite data. Below the main chart, Open Price Comparison shows the daily, weekly and monthly opening ticks and solid segments to the latest compatible price. Analytics keeps the existing chart visible while a target timeframe loads. The Market Sync waveform at the bottom shows the ratio of verified ready series to required watchlist series. See [Open Price Comparison](docs/OPEN_PRICE_COMPARISON.md), [Chart transitions](docs/CHART_TRANSITION_ARCHITECTURE.md) and [Watchlist synchronization](docs/WATCHLIST_SYNCHRONIZATION.md).

- Binance streams carry cumulative OHLCV and explicit finality. REST reconciles missed history. No credentials are needed.
- Yahoo Finance supplies delayed regular-session quotes and split-adjusted historical prices by default. Cash dividends and splits are recorded separately. Total-return candles use an explicit adjustment mode.
- Analytics defaults to daily data. Derived equity bars use exchange sessions and label shortened duration. Yahoo’s intraday coverage is limited and retained candles remain available across restarts.
- The chart shows a candle close countdown when there is an observation with a known closing boundary. The price range dashboard uses daily history regardless of the selected chart interval.

See [provider capabilities](docs/PROVIDER_CAPABILITIES.md), [watchlist synchronization](docs/WATCHLIST_SYNCHRONIZATION.md), and [verification](docs/FINAL_VERIFICATION_REPORT.md).

## Portfolio accounting

The portfolio is an internal, native-currency transaction ledger. It does not convert INR or USDT into USD for combined monetary totals.

Long and Short positions can coexist for the same instrument. Each direction has a separate FIFO balance, history, and lifecycle. They share the instrument's Market Price. Submit an explicit direction and OPEN or CLOSE action. Earlier intent values are accepted for compatibility with existing clients and backups.

### Recording workflow

1. Select a canonical instrument and enter an amount in its native currency, or choose a supported close operation.
2. Request a server-side transaction preview using a validated quote and trading rules.
3. Confirm the preview; the backend refreshes and revalidates the quote and ledger revision.
4. Persist the record atomically using an idempotency key to prevent duplicate entries.
5. Replay FIFO lots and update positions and performance. The revision-based cache avoids replaying unchanged history.

FIFO accounting allocates Entry Fees to original lots and Exit Fees at closing. The server rejects a close larger than the selected direction's Position Size. Unrealized P&L includes the remaining Entry Fees. Realized P&L includes the allocated Entry Fees and recorded Exit Fees. Timestamped provider quotes update display valuations. Delayed Yahoo Finance marks are labeled and cannot serve as live transaction references. A signed manual-price preview lets the user record an observed execution price during a provider outage.

### Performance metrics

| Metric | Definition |
| --- | --- |
| Indian net profit % | INR realised and unrealised P&L divided by lifetime gross INR opening notional |
| International net profit % | USD realised and unrealised P&L divided by lifetime gross USD opening notional |
| Crypto net profit % | USDT realised and unrealised P&L divided by lifetime gross USDT opening notional |
| Total trades taken | Number of new position lifecycles across all three markets; adding to an existing exposure does not create a new lifecycle |
| Combined profit factor | Sum of winning completed trade percentage returns divided by the absolute sum of losing completed trade percentage returns |

Net profit percentage multiplies the P&L/notional ratio by 100. It is a lifetime gross-notional measure, not an annualised or time-weighted account return. The combined profit factor is **return-based**, not conventional monetary profit factor; it combines dimensionless returns rather than adding different currencies. When winners exist but losses do not, the result is infinite; with no positive or negative eligible returns, it is undefined. Unavailable data is not substituted with zero.

### Financial precision

Schema 12 adds direction and action to the existing ledger and backfills historical operations. Existing exact decimal columns, prices, and fees are preserved. New financial inputs accept decimal strings for Python `Decimal` arithmetic. The browser values current positions from exact quantity and basis strings before converting at the display boundary. See the [implementation report](docs/PORTFOLIO_HEDGE_MODE.md).

## Technical analysis and backtesting

Analytics includes LuxAlgo's MLMA and Smart Money Concepts with configurable overlays and SQLite-backed preferences. See the [indicator implementation and licensing report](docs/ANALYTICS_INDICATORS.md).

The Python analytics engine calculates trend, momentum, volatility and volume indicators, including SMA, EMA, RSI, ATR, ADX, MACD, Bollinger Bands, Donchian Channels, relative volume, OBV, session VWAP (where applicable), MFI, CMF, CCI and Stochastic RSI. Technical ratings use the repository's local calculation implementation and provenance metadata rather than claiming that every result is a live TradingView Screener rating.

See the [technical rating source audit](backend/docs/TECHNICAL_RATING_SOURCE_AUDIT.md) for the implementation's documented reference versions and caveats.

### Trend + Donchian Breakout

| Parameter | Default |
| --- | ---: |
| Fast / slow SMA | 50 / 200 |
| RSI period / threshold | 14 / 50 |
| ADX period / minimum | 14 / 20 |
| ATR period | 14 |
| Donchian entry / exit | 20 / 10 |
| Relative volume period / minimum | 20 / 1.0 |
| Initial stop / trailing stop | 2 × ATR / 3 × ATR |
| Risk per trade | 0.5% |

The configurable single-instrument simulator validates chronological candles, excludes explicitly unfinished bars and models signals on completed closes with market entry at the next candle's open. It supports directional modes, position sizing, trading costs, slippage, protective stops and gap-through-stop fills. At least 240 candles are required, with more needed for some parameter combinations.

Results are historical simulations, not evidence of future profitability, and do not model all real-world market frictions, taxes, borrowing or broker settlement rules.

## Storage and backups

The default database is `data/tradely.sqlite3`. SQLite uses WAL, schema versioning and migration safety copies. Key data groups include:

| Data group | Tables / storage |
| --- | --- |
| Identity and watchlist | `instruments`, `instrument_aliases`, `catalogue_meta`, `watchlist` |
| Portfolio | `holding_transactions`, `portfolio_revision` |
| Market and analytics | `quote_snapshots`, `market_bars`, `market_analytics_snapshots`, `analytics_jobs` |
| News | `news_articles`, `news_article_symbols`, `news_symbol_cache` |
| Browser | IndexedDB and in-memory snapshots |

Portable backups include essential instruments, aliases, catalogue metadata, watchlist entries, ledger records and Analytics indicator preferences when present. The archive uses compressed JSON and checksums, with local retention and verification.

**Financial backups are private and must never be committed to Git.** Default destinations are `data/local_backups/` and its `secondary/` subdirectory (the legacy `BACKUP_GIT_DIR` setting now points to a local, Git-ignored mirror). Compression and checksums are not encryption. Protect backup copies with appropriate file permissions or encrypted storage, and retain an independent private copy for disk-failure recovery.

### Backup commands

Run from the repository root with the Python environment active:

```bash
python backend/app/backup/cli.py status
python backend/app/backup/cli.py create --targets local
python backend/app/backup/cli.py stats
python backend/app/backup/cli.py maintain --dry-run
```

To verify and preview restoration, replace `YOUR-BACKUP.json.gz` with an actual local backup filename:

```bash
python backend/app/backup/cli.py verify data/local_backups/YOUR-BACKUP.json.gz
python backend/app/backup/cli.py restore data/local_backups/YOUR-BACKUP.json.gz --dry-run
```

Review the dry-run output and make an independent safety copy before a real restore. Do not use overwrite or disable safety backups unless you understand the consequences. Stop other application processes before maintenance or restoration that could modify the active database. Never delete the active SQLite file to resolve an ordinary migration problem.

By default two analytics snapshots per instrument/timeframe are retained. Historical market bars are not automatically pruned, so local storage should be monitored as the watchlist grows.

## Configuration

Copy [.env.example](.env.example) to a private `.env` file in the repository root if one does not exist. The complete backend defaults are in [`backend/app/core/config.py`](backend/app/core/config.py); the environment template shows the market synchronization settings.

| Setting | Default | Purpose |
| --- | --- | --- |
| `HOST` | `127.0.0.1` | Local-only backend host setting |
| `DATABASE_PATH` | `./data/tradely.sqlite3` | SQLite database |
| `TRADINGVIEW_BRIDGE_URL` | `http://127.0.0.1:8010` | Local adapter |
| `TRADINGVIEW_HISTORY_MAX_BARS` | `20000` | Historical request ceiling |
| `MARKET_WATCHLIST_SCAN_SECONDS` | `60` | Background watchlist scan interval |
| `MARKET_STREAM_ENABLED` | `true` | Public Binance streaming |
| `TRADINGVIEW_LIVE_SEARCH_ENABLED` | `true` | Upstream instrument search |
| `MARKET_CACHE_SECONDS` | `300` | Candle cache TTL |
| `MARKET_LATEST_REFRESH_SECONDS` | `15` | Recent-bar refresh threshold |
| `MARKET_PROVIDER_MAX_CONCURRENCY` | `4` | Concurrent market requests |
| `QUOTE_CRYPTO_TTL_SECONDS` | `10` | Inactive crypto quote TTL |
| `QUOTE_GLOBAL_TTL_SECONDS` | `300` | Inactive global equity quote TTL |
| `QUOTE_INDIA_TTL_SECONDS` | `600` | Inactive Indian equity quote TTL |
| `QUOTE_ACTIVE_TTL_SECONDS` | `10` | Active quote cache TTL |
| `QUOTE_STREAM_INTERVAL_SECONDS` | `5` | SSE emission interval |
| `PORTFOLIO_EXECUTION_MAX_QUOTE_AGE_SECONDS` | `30` | Maximum reference-quote age for recording |
| `ANALYTICS_WORKER_CONCURRENCY` | `2` | Background worker concurrency |
| `ANALYTICS_WORKER_LEASE_SECONDS` | `300` | Job lease duration |
| `ANALYTICS_SNAPSHOT_RETENTION_PER_SERIES` | `2` | Prepared snapshot retention |
| `NEWS_WATCHLIST_REFRESH_SECONDS` | `300` | Watchlist news refresh |
| `BACKUP_LOCAL_DIR` | `./data/local_backups` | Primary private backup target |
| `BACKUP_GIT_DIR` | `./data/local_backups/secondary` | Legacy-named secondary local target |
| `BACKUP_LOCAL_RETENTION` | `10` | Primary backup retention |
| `MAX_RISK_FRACTION` | `0.02` | Configured risk default/limit |

Market data uses public read-only provider endpoints. Settings for the archived bridge have no effect on the application.

Frontend development proxy configuration uses `VITE_DEV_BACKEND` (default `http://127.0.0.1:8001`). The typed API client normally uses same-origin `/api` calls; `VITE_API_BASE_URL` is an optional override. Separate hosting does not remove the backend's local-only security boundary.

## API reference

The main API is under `/api`. The following groups summarise implemented routes; use FastAPI `/docs` or `/openapi.json` for complete request and response contracts.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Application health |
| GET | `/api/providers/status` | Provider request metrics |
| GET/POST | `/api/market/synchronization` | Watchlist series progress and refresh requests |
| GET | `/api/market/live-candle` | SQLite confirmed tail, forming observation, calendar status and server time |
| GET | `/api/market/price-ranges/{instrument_id}` | Daily, monthly and annual range statistics |
| GET | `/api/market/open-comparison/{instrument_id}` | Daily, weekly and monthly opens, extrema and latest compatible prices |
| GET | `/api/instruments/search` | Search catalogue and provider |
| GET | `/api/instruments/resolve` | Resolve canonical identity |
| GET | `/api/instruments/{instrument_id}` | Instrument metadata |
| GET | `/api/market/candles` | Normalised OHLCV history |
| GET | `/api/market/quotes` | Batch quotes |
| GET | `/api/market/quotes/stream` | Shared SSE quotes |
| POST | `/api/sparklines` | Batched sparkline data |
| GET / POST | `/api/watchlist` | Read/add watchlist entries |
| DELETE | `/api/watchlist/instruments/{instrument_id}` | Remove watchlist instrument |
| GET | `/api/analytics/precomputed/index` | Snapshot manifest |
| GET | `/api/analytics/precomputed/{instrument_id}/{interval}` | Prepared snapshot |
| GET | `/api/analytics/precomputed/{instrument_id}/{interval}/page` | Revision-pinned candle or indicator page |
| GET | `/api/analytics/on-demand/{instrument_id}/{interval}` | Cached or computed snapshot |
| POST | `/api/analytics/precompute/refresh` | Queue refresh jobs |
| GET | `/api/analytics/precompute/status` | Worker/job status |
| GET | `/api/instruments/{symbol}/analysis` | Instrument analysis |
| GET | `/api/instruments/{symbol}/indicators` | Indicator series |
| GET | `/api/instruments/{symbol}/technicals` | Technical summary |
| GET | `/api/instruments/{symbol}/technical-ratings` | Technical ratings |
| GET | `/api/instruments/{symbol}/analytics-snapshot` | Legacy synchronous snapshot |
| POST | `/api/backtests/trend-breakout` | Run strategy simulation |
| GET / POST | `/api/portfolio/transactions` | Read/record ledger entries |
| POST | `/api/portfolio/transactions/preview` | Validate and preview entry/close |
| POST | `/api/portfolio/transactions/status` | Read a submission outcome by idempotency key |
| POST | `/api/portfolio/transactions/cancel` | Cancel an unresolved submission or return its committed transaction ID |
| DELETE | `/api/portfolio/transactions/{transaction_id}` | Delete a ledger row if valid |
| GET | `/api/portfolio/summary` | Native-currency performance |
| GET | `/api/portfolio/snapshot` | Portfolio snapshot |
| GET | `/api/portfolio/positions` | Open positions |
| GET | `/api/portfolio/positions/{instrument_id}` | Position detail |
| GET | `/api/news` | General news feed |
| GET | `/api/news/search` | News instrument search |
| GET | `/api/news/status` | News refresh status |
| GET | `/api/news/{symbol}` | Instrument news |
| POST | `/api/news/{symbol}/refresh` | Request news refresh |
| GET | `/api/backup/status`, `/api/backup/storage` | Backup/storage diagnostics |
| POST | `/api/backup/create`, `/api/backup/verify` | Create/verify backups |
| POST | `/api/backup/restore`, `/api/backup/prune` | Restore/apply retention |

## Development and testing

### Backend

From the repository root, in the active virtual environment:

```bash
uv sync --locked --extra dev
uv run --no-sync pytest --basetemp=.pytest-backend --cov
uv run --no-sync ruff check backend scripts
```

### Frontend

```bash
cd frontend
npm ci
npm test
npm run typecheck
npm run build
cd ..
```

### Browser tests

Build the frontend first. The browser tests use a disposable local backend and database, separate from the owner's live data.

```bash
uv sync --locked --extra dev --extra browser
uv run --no-sync playwright install chromium
uv run --no-sync pytest frontend/tests/browser --basetemp=.pytest-browser
```

### Repository guards and CI

```bash
python scripts/check_secrets.py
python scripts/check_backup_limits.py
```

GitHub Actions checks the index and introduced revisions, runs the backend matrix on Linux, Windows, and macOS, and verifies coverage, frontend build artifacts, browser journeys and dependency audits. The README badge shows the latest hosted run. [CI workflow](.github/workflows/ci.yml)

See the [user guide](docs/USER_GUIDE.md) for interrupted transaction recovery and the [implementation checklist](docs/IMPLEMENTATION_CHECKLIST.md) for the status of the broader engineering work.

Performance benchmark scripts are available in [`backend/benchmarks/`](backend/benchmarks/). Use comparable workloads and distinguish provider latency from local processing time when evaluating performance.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| UI opens but API requests fail | Verify backend health on port 8001 and check that any custom `VITE_DEV_BACKEND` points to the same loopback API. |
| Provider unavailable | Check `/api/providers/status` and the market sync panel for errors and last successful coverage. |
| Transaction rejected | Verify market session, instrument currency, provider timestamp, no-delay metadata and quote freshness. Do not bypass validation. |
| Analytics slow on first load | Check provider status and analytics jobs. An uncached instrument/timeframe may require synchronous retrieval and calculation. |
| Old or inconsistent chart data | Check provenance, last confirmed candle, data adjustment and freshness; request a refresh. |
| Production UI missing or stale | Rebuild `frontend/dist/` using `npm run build`. |
| Database or backup issue | Inspect the backup status and storage diagnostics, preserve the active database and verify a backup before any restore. |

## Security and limitations

- Tradely opens without a sign-in on loopback. Local software with access to the listener can call the API. Keep the frontend and backend on loopback.
- Do not commit `.env`, session credentials, SQLite files, compressed financial backups or temporary user-data exports. Removing a tracked file from the current tree does not erase previous Git history; inspect history separately if private data may have been committed.
- Binance market data is subject to regional availability. Yahoo Finance's price delay, history depth and corporate-action revisions depend on the listing and upstream availability.
- Yahoo Finance news is informational and may be incomplete or delayed.
- SQLite and bounded background workers are designed for single-user workloads, not large multi-tenant deployments.
- Prepared analytics are not always instant on a cold cache; historical market storage can grow over time.
- Financial calculations and backtests are research tools, not broker statements, tax calculations or investment recommendations.

## Attribution

Historical source archives include the unofficial [TradingView-API](https://github.com/Mathieu2301/TradingView-API) library by Mathieu Colmon (`@mathieuc/tradingview`, declared ISC in its package metadata). The chart uses [Lightweight Charts](https://github.com/tradingview/lightweight-charts) for chart rendering. Market and news data are supplied by their respective providers. Tradely is not affiliated with or endorsed by TradingView, Binance, Yahoo Finance or any stock exchange.

The bundled library's licence declaration is available in its [package manifest](TradingView-API/TradingView-API-main/package.json). Review upstream licensing and applicable provider terms before redistributing or deploying the application. No repository-wide licence is asserted here.

---

<p align="center"><strong>Tradely</strong> · Market research, technical analysis and disciplined portfolio tracking.</p>
