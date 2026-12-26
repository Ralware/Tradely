<div align="center">

# Tradely

### Financial market intelligence & quantitative research workstation

Explore markets. Analyze price action. Test strategies. Track performance.

**Indian equities · International equities · Cryptocurrency**

[Overview](#overview) · [Workspaces](#workspaces) · [Architecture](#architecture) · [Technology](#technology-stack) · [Getting started](#getting-started) · [Documentation](#documentation)

</div>

---

## Overview

**Tradely** is a local-first financial research application that brings market intelligence, advanced technical charting, portfolio accounting, historical strategy simulation and financial news into one integrated workstation.

Built around a React and TypeScript interface and a Python-powered analytical backend, Tradely combines an instrument-aware market-data layer, a shared interactive chart engine and persistent local storage. The interface uses a pure-black design system, dedicated workspaces and a consistent sidebar-driven navigation model.

| Market intelligence | Technical research | Quantitative research |
| :--- | :--- | :--- |
| Instrument discovery | Multi-timeframe charts | Historical simulations |
| Watchlists and market statistics | Market structure and momentum | Configurable strategy parameters |
| Technical ratings and seasonality | Drawing tools and bar replay | Risk and performance analysis |
| Financial news | Comparative indicators | Portfolio and transaction accounting |

Use Analytics to inspect instruments and SuperView to replay closed candles, adjust studies or annotate a chart. Portfolio tracks manually entered long and short FIFO lots in their own currencies. Backtesting runs Trend + Donchian on one timeframe at a time with historical preflight, latest or fixed evaluation ends, and recoverable local jobs. Saved experiments retain their observations, assumptions and indexed trade ledgers. The research API supports dataset registration, checkpointed walk-forward studies and explicit holdout reveals. See the [research methods](docs/research/README.md) and [Phase II engineering report](docs/verification/BACKTESTING_PHASE_II.md).

## Workspaces

Tradely organizes its research environment into six connected workspaces, each with a dedicated purpose.

```mermaid
flowchart TD
    T["TRADELY WORKSTATION"]
    T --> W["01 · Watchlist"]
    T --> A["02 · Analytics"]
    T --> S["03 · SuperView"]
    T --> P["04 · Portfolio"]
    T --> B["05 · Backtesting"]
    T --> N["06 · News"]
    classDef root fill:#101827,stroke:#1685ff,color:#f5f5f5,stroke-width:2px
    classDef module fill:#111827,stroke:#475569,color:#f5f5f5
    class T root
    class W,A,S,P,B,N module
```

### 01 — Watchlist

A centralized dashboard for tracking selected financial instruments and accessing research quickly.

- Search for companies, equity tickers and cryptocurrency pairs using instrument-aware discovery.
- Maintain a persistent watchlist with quotes, price changes and historical sparklines.
- Monitor background synchronization and refresh market data on demand.
- Navigate directly to the research workspaces for a selected instrument.

### 02 — Analytics

A comprehensive instrument-level research environment combining market data and technical context.

| Research area | Capabilities |
| :--- | :--- |
| **Overview** | Interactive price history, key market statistics, historical performance, price ranges and open-price comparisons |
| **Technicals** | Aggregate technical ratings, moving averages, oscillators, individual indicator values and provisional ratings |
| **Seasonals** | Historical seasonal behavior and performance patterns |
| **Markets** | Comparative market analysis, spot statistics and associated perpetual-market statistics for supported instruments |
| **News** | Instrument-specific financial headlines and source articles |

Analytics uses prepared snapshots, historical candle caching and background watchlist synchronization to streamline repeated instrument and timeframe analysis.

[Analytics documentation](docs/workspaces/ANALYTICS.md)

### 03 — SuperView

Tradely's dedicated charting and price-action research environment, built on **Lightweight Charts 5.3.0** and a shared chart engine.

| Charting | Technical tools | Research controls |
| :--- | :--- | :--- |
| Candlestick and OHLC bar | SMC + SuperTrend | Historical bar replay |
| Line, area and baseline | Squeeze Momentum | Playback speed and stepping |
| Volume histogram | Configurable indicator catalog | Go-to-date navigation |
| Timeframe and range controls | Trendlines, rectangles and channels | Focus mode |
| Exchange / UTC time display | Long and short risk/reward drawings | Browser price alerts |
| Live candle updates | Volume profile and session highlighting | Indicator presets |

#### Indicator ecosystem

| Category | Available studies |
| :--- | :--- |
| **Research indicators** | Smart Money Concepts (SMC) + SuperTrend, Squeeze Momentum |
| **Price overlays** | SMA, EMA, Bollinger Bands, VWAP |
| **Oscillators** | RSI, MACD, ATR, Momentum, Rate of Change, Percentage Change, Volume |
| **Cross-instrument comparisons** | Correlation, Ratio, Spread |
| **Chart plugins** | Volume Profile, Session Highlighting |

The indicator catalog brings together configurable inputs, style controls, visibility settings and reusable presets. Drawings, chart navigation and replay share the same underlying chart infrastructure.

#### Historical replay

```mermaid
flowchart LR
    H["Historical candles"] --> S["Select replay start"]
    S --> V["Reveal candles to cursor"]
    V --> I["Update chart and studies"]
    I --> R{"Replay control"}
    R -->|Step or play| V
    R -->|Exit| L["Return to live chart"]
    classDef node fill:#111827,stroke:#475569,color:#f5f5f5
    classDef active fill:#10243b,stroke:#1685ff,color:#f5f5f5
    class H,S,I,R,L node
    class V active
```

[SuperView documentation](docs/workspaces/SUPERVIEW.md) · [Chart engine](docs/engineering/CHART_ENGINE.md) · [Replay engine](docs/engineering/REPLAY_ENGINE.md)

### 04 — Portfolio

A local transaction ledger for recording positions and studying portfolio performance with precise accounting.

- Record and manage long and short position opens and closes.
- Track open positions, transaction history, allocated fees and FIFO lots.
- Calculate realized and unrealized profit and loss in each instrument's native currency.
- Review transaction calculations before confirmation.
- Recover interrupted submissions using idempotent transaction identities and ledger-status checks.

```mermaid
flowchart LR
    A["Transaction entry"] --> B["Server-side preview"]
    B --> C["Validate and confirm"]
    C --> D[("SQLite ledger")]
    D --> E["FIFO lot accounting"]
    E --> F["Positions and P&L"]
    classDef node fill:#111827,stroke:#475569,color:#f5f5f5
    classDef active fill:#10243b,stroke:#1685ff,color:#f5f5f5
    class A,B,C,E,F node
    class D active
```

[Portfolio documentation](docs/workspaces/PORTFOLIO.md) · [Financial calculations](docs/FINANCIAL_CALCULATIONS.md)

### 05 — Backtesting

A quantitative research workspace for evaluating the implemented **Trend + Donchian Breakout** strategy against historical market data.

**Strategy configuration**

| Component | Configurable parameters |
| :--- | :--- |
| Trend | Fast and slow SMA periods, ADX period and minimum ADX |
| Momentum | RSI period and confirmation threshold |
| Breakout | Donchian entry and exit lookbacks |
| Volume | Relative volume lookback and threshold |
| Risk | Initial and trailing ATR stops, capital, risk per trade and maximum position allocation |
| Execution | Long-only, short-only or long/short; modeled commissions and slippage |

The workspace exposes **1H, 2H, 4H, 1D and 1W** backtesting intervals according to instrument capabilities, configurable historical data policies, named strategy presets and comparisons between runs.

```mermaid
flowchart TD
    A["Instrument + timeframe + configuration"] --> B["Historical candle preparation and warm-up"]
    B --> C["Completed-candle indicator calculations"]
    C --> D["Trend, momentum and breakout signals"]
    D --> E["Next-bar execution and risk management"]
    E --> F["Trade ledger and equity history"]
    F --> G["Returns and benchmark comparison"]
    F --> H["Drawdown and risk statistics"]
    F --> I["Trade-level performance"]
    classDef node fill:#111827,stroke:#475569,color:#f5f5f5
    classDef active fill:#10243b,stroke:#1685ff,color:#f5f5f5
    class A,B,C,D,E,F node
    class G,H,I active
```

#### Metrics available from the simulation engine

| Returns | Risk | Trade statistics |
| :--- | :--- | :--- |
| Net and gross P&L | Maximum drawdown | Trade count and win rate |
| Net return and CAGR | Sharpe and Sortino ratios | Profit factor and payoff ratio |
| Buy-and-hold comparison | Calmar ratio | Average winning and losing trade |
| Excess return | Annualized volatility | Expectancy per trade |
| Equity curve | Recovery factor and drawdown curve | Fees and execution costs |

[Backtesting documentation](docs/workspaces/BACKTESTING.md) · [Simulation methodology](docs/BACKTESTING_METHODOLOGY.md)

### 06 — News

A dedicated financial news workspace powered by Yahoo Finance, with a general market feed, instrument-specific article discovery, date-range filters, refresh controls and links to original publications.

## Architecture

Tradely separates presentation, chart rendering, application services, market-data providers and persistence. The frontend communicates with the local FastAPI service through HTTP APIs and server-sent events (SSE) for quote updates.

```mermaid
flowchart TB
    subgraph UI["Presentation layer"]
        direction LR
        W["Six research workspaces"]
        C["Shared chart engine"]
        W --- C
    end
    subgraph CLIENT["Client-side research and caching"]
        direction LR
        I["Indicators and drawings"]
        R["Replay and live candle state"]
        BC[("Memory + IndexedDB")]
    end
    subgraph API["Python · FastAPI application"]
        direction LR
        M["Instruments and market data"]
        A["Analytics and jobs"]
        P["Portfolio accounting"]
        B["Backtesting"]
        N["News and backup services"]
    end
    subgraph DATA["Data layer"]
        direction LR
        DB[("SQLite")]
        SP["Binance Spot"]
        FU["Binance Futures"]
        YF["Yahoo Finance"]
    end
    C --> I
    C --> R
    W <--> BC
    UI <-->|"HTTP / SSE"| API
    A --> M
    B --> M
    P --> M
    M --> SP
    M --> FU
    M --> YF
    N --> YF
    M --> DB
    A --> DB
    P --> DB
    N --> DB
    classDef client fill:#10243b,stroke:#1685ff,color:#f5f5f5
    classDef service fill:#111827,stroke:#64748b,color:#f5f5f5
    classDef store fill:#112923,stroke:#00a67a,color:#f5f5f5
    class W,C,I,R client
    class M,A,P,B,N,SP,FU,YF service
    class BC,DB store
```

### Market data & intelligence

| Market / dataset | Active provider | Application role |
| :--- | :--- | :--- |
| Indian equities | Yahoo Finance | Quotes, historical candles and equity research |
| International equities | Yahoo Finance | Quotes, historical candles and equity research |
| Cryptocurrency | Binance Spot | Spot quotes, OHLCV history and market statistics |
| Crypto derivatives | Binance Futures | Associated perpetual-market statistics |
| Financial news | Yahoo Finance | General and instrument-specific headlines |

The instrument layer resolves canonical instrument identities, exchanges, currencies, provider mappings, available timeframes and market capabilities. Shared services handle candle finality, aggregation, market sessions, data freshness, provenance and dataset revisions.

### Data lifecycle

```mermaid
flowchart LR
    P["Market providers"] --> M["Instrument resolution and normalization"]
    M --> V["Session, finality and freshness checks"]
    V --> D[("SQLite candle history")]
    D --> A["Analytics and prepared snapshots"]
    A --> B[("Memory and IndexedDB")]
    B --> U["Charts and workspaces"]
    V -->|Live updates| U
    classDef node fill:#111827,stroke:#475569,color:#f5f5f5
    classDef store fill:#112923,stroke:#00a67a,color:#f5f5f5
    classDef active fill:#10243b,stroke:#1685ff,color:#f5f5f5
    class P,M,V,A node
    class D,B store
    class U active
```

SQLite serves as the durable local store for market candles, coverage metadata, watchlists, portfolio records, analytics jobs and prepared snapshots. Browser memory and IndexedDB accelerate repeated access, with cached snapshots validated against dataset identity and revision metadata.

### Local-first engineering

| Area | Implementation |
| :--- | :--- |
| **Application boundary** | Loopback-bound backend and local browser workstation |
| **Financial precision** | Decimal-safe portfolio accounting and native-currency valuation |
| **Data integrity** | Canonical instrument identifiers, candle finality, dataset revisions and provenance |
| **Responsive data access** | Prepared analytics, shared quote delivery, background sync and validated caches |
| **Recovery** | Versioned portable backups, checksums, restore validation and database migration safeguards |
| **Interface** | Pure-black design tokens, reusable UI controls, responsive sidebar and shared chart primitives |

[Architecture reference](docs/ARCHITECTURE.md) · [Market data](docs/engineering/MARKET_DATA.md) · [Storage and caching](docs/engineering/STORAGE_AND_CACHING.md)

## Technology stack

```mermaid
flowchart TB
    subgraph F["01 · Frontend"]
        direction LR
        RE["React 19"] --- TS["TypeScript 5.9"] --- VI["Vite 7"]
        LC["Lightweight Charts 5.3"] --- TW["Tailwind CSS 3"]
    end
    subgraph B["02 · Backend"]
        direction LR
        PY["Python 3.11–3.14"] --- FA["FastAPI"] --- UV["Uvicorn"]
        PD["Pandas + NumPy"] --- Pyd["Pydantic"]
    end
    subgraph D["03 · Persistence and integrations"]
        direction LR
        SQ["SQLite"] --- ID["IndexedDB"]
        BN["Binance APIs"] --- YF["Yahoo Finance"]
    end
    subgraph Q["04 · Development and verification"]
        direction LR
        VIT["Vitest"] --- PT["pytest"] --- PW["Playwright"] --- RF["Ruff"]
    end
    F --> B
    B --> D
    Q -.-> F
    Q -.-> B
    classDef tech fill:#111827,stroke:#475569,color:#f5f5f5
    class RE,TS,VI,LC,TW,PY,FA,UV,PD,Pyd,SQ,ID,BN,YF,VIT,PT,PW,RF tech
```

| Layer | Technologies |
| :--- | :--- |
| Frontend | React 19, TypeScript 5.9, React Router 7, Vite 7, Tailwind CSS 3 |
| Charting | Lightweight Charts 5.3.0, custom chart primitives and indicator registry |
| Backend | Python, FastAPI, Uvicorn, Pydantic, HTTPX, WebSockets |
| Financial computation | Pandas, NumPy, Python Decimal, exchange-calendars |
| Persistence | SQLite, IndexedDB, browser memory and local preferences |
| Data integrations | Binance Spot and Futures APIs, yfinance |
| Development | uv, npm, Ruff, pytest, Vitest, Playwright |

## Getting started

### Requirements

| Tool | Version |
| :--- | :--- |
| Python | 3.11–3.14 (Windows launcher prefers 3.12) |
| Node.js | 22.12 or later |
| npm | Included with Node.js |
| Git | For cloning the repository |

An internet connection is needed for dependency installation and market-data retrieval.

### 1. Clone the repository

```bash
git clone https://github.com/Ralware/Tradely.git
cd Tradely
```

### 2. Start Tradely

**Windows — Command Prompt**

```bat
run.bat
```

**Linux / macOS**

```bash
chmod +x run.sh
./run.sh
```

The launchers verify the environment, install required dependencies when needed and start the local frontend and backend services.

### 3. Open the workstation

| Service | Local address |
| :--- | :--- |
| Tradely workstation | [localhost:5173](http://localhost:5173) |
| FastAPI backend | [127.0.0.1:8001](http://127.0.0.1:8001) |
| Interactive API documentation | [127.0.0.1:8001/docs](http://127.0.0.1:8001/docs) |
| OpenAPI schema | [127.0.0.1:8001/openapi.json](http://127.0.0.1:8001/openapi.json) |

FastAPI also serves the committed frontend production build when running without the Vite development server.

## Repository structure

```text
Tradely/
├── backend/
│   ├── app/
│   │   ├── api/               REST API routes
│   │   ├── backup/            Portable backups and recovery
│   │   ├── core/              Database, sessions, candles and execution rules
│   │   ├── instruments/       Catalogue, resolution and provider mappings
│   │   ├── providers/         Binance and Yahoo Finance integrations
│   │   ├── services/          Analytics, indicators, portfolio and backtesting
│   │   └── main.py            FastAPI application
│   ├── benchmarks/            Backend performance benchmarks
│   └── tests/                 Backend and financial calculation tests
├── frontend/
│   ├── src/
│   │   ├── components/        Workspace, chart and shared UI components
│   │   ├── contexts/          Shared instrument context
│   │   ├── hooks/             Data and research hooks
│   │   ├── indicators/        Technical studies and research indicator registry
│   │   ├── pages/             Six primary workspaces
│   │   ├── services/          API, quote, replay and caching services
│   │   ├── styles/            Design tokens and workstation styling
│   │   └── utils/             Formatting, precision and data utilities
│   ├── dist/                  Committed production build
│   └── tests/browser/         Browser interaction tests
├── data/                      Local data directory
├── docs/                      User and engineering documentation
├── scripts/                   Environment, startup and maintenance utilities
├── pyproject.toml             Python project configuration
├── uv.lock                    Locked Python dependencies
├── requirements.txt           Launcher dependency export
├── run.bat                    Windows launcher
└── run.sh                     Linux / macOS launcher
```

## Development

Install the locked Python development environment from the repository root using [uv](https://docs.astral.sh/uv/):

```bash
uv sync --locked --extra dev
```

Install frontend dependencies:

```bash
cd frontend
npm ci
```

### Backend checks

From the repository root:

```bash
uv run --no-sync ruff check backend scripts
uv run --no-sync mypy
uv run --no-sync pytest --basetemp=.pytest-backend --cov --cov-branch --cov-fail-under=75
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
```

The production build updates `frontend/dist/`, which is maintained alongside the frontend source.

### Browser verification

From the repository root:

```bash
uv sync --locked --extra dev --extra browser
uv run --no-sync playwright install chromium
cd frontend && npm ci && npm run build && cd ..
uv run --no-sync pytest frontend/tests/browser --basetemp=.pytest-browser
```

[Development guide](docs/DEVELOPMENT.md) · [Dependency management](docs/DEPENDENCY_MANAGEMENT.md)

## Backup & recovery

Tradely includes a portable, versioned backup system with checksums, verification and dry-run restore operations for selected user records. Market-data and analytics caches are managed separately from portable user backups.

From the repository root, using the managed Python environment:

```bash
# Inspect backup status
uv run --no-sync python -m app.backup.cli status

# Create a local portable backup
uv run --no-sync python -m app.backup.cli create --targets local

# Verify a backup (replace PATH with the generated file path)
uv run --no-sync python -m app.backup.cli verify PATH

# Preview restoration before applying changes
uv run --no-sync python -m app.backup.cli restore PATH --dry-run
```

[Backup and recovery guide](docs/BACKUP_AND_RECOVERY.md) · [Startup recovery](docs/STARTUP_RECOVERY.md)

## Documentation

| Guide | Description |
| :--- | :--- |
| [Documentation index](docs/README.md) | Central project documentation |
| [User guide](docs/USER_GUIDE.md) | Application workflows and research results |
| [Architecture](docs/ARCHITECTURE.md) | System components, data flow and persistence |
| [API reference](docs/API_REFERENCE.md) | Backend API structure and integration |
| [Development](docs/DEVELOPMENT.md) | Setup, testing and build workflows |
| [Chart engine](docs/engineering/CHART_ENGINE.md) | Shared chart infrastructure |
| [Indicators](docs/engineering/INDICATORS.md) | Technical and research indicator system |
| [Drawing tools](docs/engineering/DRAWING_TOOLS.md) | Chart annotations and drawing primitives |
| [Replay engine](docs/engineering/REPLAY_ENGINE.md) | Historical chart playback architecture |
| [Market data](docs/engineering/MARKET_DATA.md) | Providers, normalization and dataset handling |
| [Storage and caching](docs/engineering/STORAGE_AND_CACHING.md) | SQLite, browser caches and persistence |
| [Design system](docs/engineering/DESIGN_SYSTEM.md) | Interface components and visual foundations |
| [Financial calculations](docs/FINANCIAL_CALCULATIONS.md) | Portfolio and performance methodology |
| [Backtesting methodology](docs/BACKTESTING_METHODOLOGY.md) | Historical strategy simulation rules |
| [Backup and recovery](docs/BACKUP_AND_RECOVERY.md) | Portable backups and restoration |
| [Security and privacy](docs/SECURITY.md) | Local-first security and data handling |
| [Third-party licenses](docs/THIRD_PARTY_LICENSES.md) | Attribution and licensing information |
| [Project audit](docs/verification/PROJECT_AUDIT_2026_12_25.md) | Test results, fixes and remaining gaps |
| [TradingView workstation overhaul](docs/overhaul/IMPLEMENTATION_REPORT.md) | TradingView-fidelity theme, layout, visual verification and performance report |

## Security, privacy, and limitations

Tradely is designed for a single user on loopback and opens without sign-in. Keep the backend bound to `127.0.0.1`; do not expose it to an untrusted network. The local SQLite database and backup files can contain private financial records. Do not commit `.env`, databases, backups, account/session data, or screenshots containing personal information. Backups are checksummed, not encrypted; protect them with filesystem permissions or encrypted storage.

Quotes, market sessions, corporate-action adjustments, history depth, and news depend on third-party services and may be delayed, unavailable, or revised. Accounting and backtesting are research tools, not brokerage statements, tax calculations, or investment advice. See [Security](docs/SECURITY.md) and [known limitations](docs/README.md#known-limitations).

## Third-party attribution

Tradely retains required Lightweight Charts attribution, its Apache-2.0 license and NOTICE in the production assets, and credits for third-party indicator implementations. Some supplied indicator code has unresolved redistribution permissions; see [Third-party licenses](docs/THIRD_PARTY_LICENSES.md). The historical unofficial TradingView market-data integration has been retired; its removal does not remove the independent Lightweight Charts dependency or its attribution. No repository-wide license is asserted here.

---

<div align="center">

**Tradely**

*One workstation for market intelligence, technical analysis and systematic research.*

</div>
