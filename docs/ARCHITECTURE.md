# Architecture

Tradely is a local-first, single-user application. The React frontend is served by Vite during development and by FastAPI from the committed `frontend/dist/` bundle in production mode. FastAPI owns application APIs, instrument resolution, market-data policy, analytics jobs, portfolio calculations, backtesting, and backup operations. SQLite is the durable local store; browser memory and IndexedDB are caches.

## System context

```mermaid
flowchart LR
  UI[React and TypeScript]
  CHART[Shared chart engine<br/>Lightweight Charts 5.3.0]
  IND[Indicator system]
  DRAW[Drawing tools]
  REPLAY[Replay engine]
  API[FastAPI]
  MARKET[Market-data services]
  ANALYTICS[Analytics and jobs]
  PORT[Portfolio engine]
  BT[Backtesting engine]
  NEWS[News service]
  DB[(SQLite)]
  CACHE[(Browser memory and IndexedDB)]
  BACKUP[Local backup and recovery]
  BINANCE[Binance Spot]
  FUTURES[Binance Futures<br/>supported derivatives statistics]
  YAHOO[Yahoo Finance]
  UI --> CHART
  CHART --> IND
  CHART --> DRAW
  CHART --> REPLAY
  UI <--> CACHE
  UI <-->|HTTP and SSE| API
  API --> MARKET
  API --> ANALYTICS
  API --> PORT
  API --> GATE[Calendar and coverage checks]
  GATE --> BT
  BT --> METRICS[Close-marked metrics]
  BT --> ARCHIVE[(Local experiment and dataset files)]
  ARCHIVE --> REPRO[Offline reproduction]
  REPRO --> BT
  API --> NEWS
  API --> BACKUP
  MARKET --> DB
  ANALYTICS --> MARKET
  ANALYTICS --> DB
  PORT --> DB
  PORT --> MARKET
  BT --> MARKET
  NEWS --> DB
  MARKET --> BINANCE
  MARKET --> YAHOO
  API --> FUTURES
  BACKUP --> DB
```

## Market data and persistence

The active market-data services dispatch cryptocurrency market data to Binance Spot and equity data to Yahoo Finance. Binance Futures is used for supported derivatives statistics. Yahoo Finance also supplies supported news. The former unofficial TradingView data adapter and Node bridge are retired and are not used by application startup or active dispatch. Historical provider identifiers remain valid provenance for older stored observations and are not renamed by this cleanup.

Market history, coverage, provenance and revision metadata are stored in SQLite. Durable analytics jobs and prepared snapshots share the market services. Browser caches are regenerable and validated against backend dataset identity before reuse. Backup and restoration preserve user records and historical datasets; they do not require resetting the database.

## Portfolio and backtesting

The portfolio is a manual transaction ledger. Server-side preview and confirmation validate inputs, quote eligibility and ledger revision before writing an idempotent transaction. Long and short positions are accounted for independently using FIFO lots and decimal-safe monetary calculations in each instrument's native currency.

Backtesting validates completed session windows and replays ordered publications at eligible execution opens. The strategy registry supplies parameter schemas to the browser and decisions to the simulator. Local jobs journal submission identities and terminal status next to the portfolio database. Content-addressed dataset and experiment files remain authoritative, and a regenerable SQLite index serves compact results, filtered trades and saved price windows. Registered research datasets and checkpointed studies have independent local stores. See the [backtesting methodology](BACKTESTING_METHODOLOGY.md) and [Phase II implementation report](verification/BACKTESTING_PHASE_II.md).

## Frontend charting

The shared chart engine is built on TradingView Lightweight Charts 5.3.0 under Apache-2.0. Indicator rendering, drawing tools, SuperView, and replay build on this chart infrastructure. Required library attribution and packaged license/NOTICE assets are retained. This charting dependency is separate from the retired unofficial market-data integration.

See the [documentation index](README.md) for user, workspace and engineering guides.
