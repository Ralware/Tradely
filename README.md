# Tradely

Tradely is a private, single-user workstation for exploring market data, researching charts and indicators, recording a local portfolio ledger, and simulating supported strategies. It runs on your computer. Market data and news need an internet connection; watchlists, transactions, preferences, and historical datasets are stored locally. Tradely does not connect to a brokerage or place trades.

## Research workflow

Use Analytics to inspect a listing and SuperView to replay closed candles, adjust studies or annotate a chart. Portfolio tracks manually entered long and short FIFO lots in their own currencies. Backtesting runs Trend + Donchian on one timeframe at a time. The baseline uses theoretical quantities and zero costs. Saved experiments retain the data fingerprint, assumptions and trades. See [research methods](docs/research/README.md) and the [verification report](docs/verification/OVERHAUL_2026_12.md).

```mermaid
flowchart LR
  UI[React and Lightweight Charts] --> API[FastAPI on loopback]
  API --> Services[Market, ledger and research services]
  Services --> Data[(Local SQLite)]
  Services --> Providers[Market data and news]
  Services --> Runs[Local experiment archives]
```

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
uv run --no-sync mypy backend/app/services/execution.py backend/app/services/observations.py backend/app/research
uv run --no-sync pytest --basetemp=.pytest-backend --cov --cov-branch --cov-fail-under=75
cd frontend
npm run lint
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
