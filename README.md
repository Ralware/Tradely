<p align="center">
  <img src="frontend/logo.png" alt="Tradely logo" width="76" />
</p>
<h1 align="center">Tradely</h1>
<p align="center"><strong>A local-first financial market analysis, advanced charting, portfolio tracking and quantitative research workstation.</strong></p>
<p align="center">Indian equities · International equities · Cryptocurrency</p>
<p align="center">
  <a href="https://github.com/Ralware/Tradely/actions/workflows/ci.yml"><img src="https://github.com/Ralware/Tradely/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <img src="https://img.shields.io/badge/Python-3.11%E2%80%933.14-3776AB?logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/React-19-149ECA?logo=react" alt="React" />
  <img src="https://img.shields.io/badge/TypeScript-5.9-3178C6?logo=typescript" alt="TypeScript" />
  <img src="https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi" alt="FastAPI" />
  <img src="https://img.shields.io/badge/SQLite-local%20storage-003B57?logo=sqlite" alt="SQLite" />
</p>

Tradely is a private, single-user workstation for exploring market data, researching charts and indicators, recording a local portfolio ledger, and simulating supported strategies. It runs on your computer. Market data and news need an internet connection; watchlists, transactions, preferences, and historical datasets are stored locally. Tradely does not connect to a brokerage or place trades.

## Features

- **Analytics:** instrument overview, interactive charts, historical performance, technical ratings, market and supported derivatives statistics, seasonality, comparisons, news, and a resizable watchlist.
- **SuperView:** advanced charts powered by Lightweight Charts, chart types, shared chart infrastructure, configurable indicators, volume profile, session highlighting, trendlines, rectangles, channels, risk/reward drawings, browser price alerts, and historical bar replay. Drawings and chart navigation remain usable across replay and symbol changes.
- **Portfolio:** manually recorded long and short transactions, FIFO lots, fees, realized and unrealized P&L, and native-currency accounting.
- **Backtesting:** supported historical strategy simulations, performance statistics, equity curves, and risk metrics. Results are research, not a forecast.
- **Data infrastructure:** shared provider services, SQLite candle history and provenance, browser caching, background watchlist synchronization, and backup and recovery.

## Supported markets and data

| Data | Source | Notes |
| --- | --- | --- |
| Cryptocurrency market data | Binance Spot | Public market endpoints; no account credentials are required. |
| Supported derivatives statistics | Binance Futures | Used for the supported derivatives metrics, not as the general candle provider. |
| Indian and international equities | Yahoo Finance | Availability, delay, and history depend on the instrument and upstream service. |
| Financial news | Yahoo Finance | Informational and potentially delayed or incomplete. |

Provider coverage varies by symbol, exchange, interval, and upstream availability. Tradely retains provider and dataset provenance alongside cached market history.

## Quick start

### Requirements

- Python 3.11–3.14 (the Windows launcher prefers Python 3.12)
- Node.js 22.12 or later and npm
- Git and internet access for first-time dependency installation and market data

Clone the repository and start Tradely:

```bash
git clone https://github.com/Ralware/Tradely.git
cd Tradely
```

**Windows:** run `run.bat` from the repository directory. **Linux/macOS:** run `chmod +x run.sh && ./run.sh`. The launchers verify dependencies and start the local backend and frontend. Open <http://localhost:5173>; the FastAPI service listens on `127.0.0.1:8001`.

The backend serves the committed `frontend/dist/` production build when used without the Vite development server. Rebuild it after frontend source changes with `cd frontend && npm ci && npm run build`.

## Workspaces

Analytics is the instrument research and watchlist workspace. SuperView is the advanced charting and replay workspace. Portfolio is a manual research ledger with native-currency FIFO accounting. Backtesting runs the strategies implemented in the application against historical data. See the [User Guide](docs/USER_GUIDE.md) and the [workspace documentation](docs/README.md#workspaces).

## Technology and repository layout

The frontend uses React 19, TypeScript, Vite, and **Lightweight Charts 5.3.0**. The backend uses Python, FastAPI, Pandas/NumPy, and SQLite. Chart indicators and drawings are implemented in the shared chart/research infrastructure; portfolio calculations use decimal-safe accounting logic.

```text
backend/                 FastAPI application, providers, services, tests
frontend/src/            React application and chart/research components
frontend/dist/           Required committed production build
scripts/                 Startup verification and repository guards
docs/                    User, architecture, security and engineering documentation
run.bat, run.sh          Windows and Unix launchers
```

The application flow is summarized in [Architecture](docs/ARCHITECTURE.md). The codebase is organized around the current React client, shared chart engine, FastAPI services, and local SQLite storage; the retired unofficial market-data bridge is not part of startup or active provider dispatch.

## Install, develop, and test

For the managed Python environment, run `uv sync --locked --extra dev`. Frontend dependencies are installed with `cd frontend && npm ci`. Common checks from the repository root are:

```bash
uv run --no-sync ruff check backend scripts
uv run --no-sync pytest --basetemp=.pytest-backend --cov
cd frontend
npm run typecheck
npm test
npm run build
```

Browser tests and additional repository guards are described in [Development](docs/DEVELOPMENT.md). GitHub Actions verifies tests, the committed frontend build, dependency audits, startup recovery, browser journeys, and secret/backup protections.

## Documentation

- [Documentation index](docs/README.md)
- [Architecture](docs/ARCHITECTURE.md)
- [User Guide](docs/USER_GUIDE.md)
- [API Reference](docs/API_REFERENCE.md)
- [Development and testing](docs/DEVELOPMENT.md)
- [Security and privacy](docs/SECURITY.md)
- [Third-party licenses and attribution](docs/THIRD_PARTY_LICENSES.md)
- Workspace guides: [Analytics](docs/workspaces/ANALYTICS.md), [SuperView](docs/workspaces/SUPERVIEW.md), [Portfolio](docs/workspaces/PORTFOLIO.md), [Backtesting](docs/workspaces/BACKTESTING.md)
- Engineering references: chart engine, indicators, drawings, replay, market data, storage and design system are indexed in [Engineering documentation](docs/README.md#engineering).
- Verification notes: [test report](docs/verification/TEST_REPORT.md) and [performance verification](docs/verification/PERFORMANCE.md).

## Security, privacy, and limitations

Tradely is designed for a single user on loopback and opens without sign-in. Keep the backend bound to `127.0.0.1`; do not expose it to an untrusted network. The local SQLite database and backup files can contain private financial records. Do not commit `.env`, databases, backups, account/session data, or screenshots containing personal information. Backups are checksummed, not encrypted; protect them with filesystem permissions or encrypted storage.

Quotes, market sessions, corporate-action adjustments, history depth, and news depend on third-party services and may be delayed, unavailable, or revised. Accounting and backtesting are research tools, not brokerage statements, tax calculations, or investment advice. See [Security](docs/SECURITY.md) and [known limitations](docs/README.md#known-limitations).

## Third-party attribution

Tradely retains required Lightweight Charts attribution, its Apache-2.0 license and NOTICE in the production assets, and credits for third-party indicator implementations. Some supplied indicator code has unresolved redistribution permissions; see [Third-party licenses](docs/THIRD_PARTY_LICENSES.md). The historical unofficial TradingView market-data integration has been retired; its removal does not remove the independent Lightweight Charts dependency or its attribution. No repository-wide license is asserted here.

---

<p align="center"><strong>Tradely</strong> · Research, charting and disciplined portfolio tracking.</p>
