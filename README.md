# Tradely

Tradely is a local market research workstation. A React and TypeScript client consumes a FastAPI service on the same origin. SQLite holds local records and market caches. Browser preferences and drawings also depend on the browser profile and origin.

| Workspace | What you can do |
| --- | --- |
| [Watchlist](frontend/src/pages) at `/` | Search listings, follow quotes, compare historical returns and inspect technical ratings |
| `/superview` | Change timeframes and chart types, study indicators, draw, set browser alerts and replay closed candles |
| [Smart Screener](docs/smart-screener.md) at `/screener` | Combine timeframe-specific SMC, Squeeze Momentum and SuperTrend conditions, inspect matches, save local presets and open SuperView |
| `/portfolio` | Record and close long and short positions and review valuations |
| `/backtesting` | Configure an experiment, run or cancel jobs and inspect results, trades and saved runs |
| `/news` | Browse international and market headlines by topic, country, publisher, date, watchlist or listing |
| `/preferences.html` | Export and restore supported browser preferences |

The older `/analysis`, `/dashboard`, `/stocks` and `/crypto` links open Watchlist. Binance and Yahoo Finance coverage, adjustment, delay and history vary by listing. Check timestamps, price basis and warnings before comparing data. Price alerts require the appropriate chart to be open with live observations. Screener alerts require the saved query running in live mode on the open screener page and the local backend.

Open **News → Event Intelligence** to compare historical observations and investigate differences between headline language and subsequent returns. Enable **News Events** on SuperView for chart markers. The [event research guide](docs/news-intelligence.md) covers timing, study filters, benchmarks, replay and limitations.

The [news guide and verification report](docs/news-discovery.md) covers symbol recognition, provider settings, ranking, data handling and coverage limits. News starts on **All News** sorted by **Latest**, even with an empty Watchlist. SuperView's **Instrument news** panel follows the selected chart. Sentiment describes explicit price moves in headlines and has no effect on trading or backtests.

## Application screenshots

### SuperView
![SuperView charting workspace](pictures/superview.png)

### Watchlist
![Watchlist and instrument analytics](pictures/watchlist.png)

### Smart Screener
![Smart Screener workspace](pictures/screener.png)

### Portfolio
![Portfolio workspace](pictures/portfolio.png)

### Backtesting
![Backtesting workspace](pictures/backtester.png)

### News
![News and market research workspace](pictures/news.png)

## Run locally

Install Python 3.12 (supported range 3.11 through 3.14) and Node.js 22.12+ with npm. Start `run.bat` on Windows or `bash run.sh` on macOS/Linux. The launcher prepares dependencies and starts the API on `127.0.0.1:8001` and Vite on `127.0.0.1:5173`. Vite proxies `/api` to FastAPI. Use `--no-browser` to suppress browser launch or `--smoke` to check startup and stop services started by the launcher.

Defaults work without provider keys. For overrides, copy [.env.example](.env.example) to `.env` in the repository root and [frontend/.env.example](frontend/.env.example) to `frontend/.env` as needed. Keep `VITE_API_BASE_URL` empty for same-origin requests. Treat every `VITE_` value as public. Keep databases, credentials, private exports, private screenshots and backups out of Git.

## Develop and build

From the root, install [uv](https://docs.astral.sh/uv/) and run the following commands. The browser extra is for Playwright.

```sh
uv sync --locked --python 3.12 --extra dev --extra browser
npm --prefix frontend ci
npm --prefix frontend run build
uv run --no-sync uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8001
```

Open [the built app](http://127.0.0.1:8001/) or [the health endpoint](http://127.0.0.1:8001/api/health). For hot reload, run `npm --prefix frontend run dev` in another terminal. Rebuild and restart FastAPI after changing the static client.

**Local deployment requires a build.** Keep the generated `frontend/dist` beside `backend` under the project root, including both HTML entry points, hashed assets, route metadata and licenses. Build before starting FastAPI or running the integration suites. The repository excludes generated output. Keep the API on loopback. Public or multi-user hosting needs separate authentication, authorization and data isolation.

## Validate changes

```sh
npm --prefix frontend run lint -- --max-warnings=0
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
uv run --no-sync ruff check backend scripts
uv run --no-sync mypy
uv run --no-sync pytest --cov --cov-branch --cov-fail-under=75
uv run --no-sync playwright install chromium
uv run --no-sync pytest frontend/tests/browser
python scripts/check_secrets.py
python scripts/check_backup_limits.py
```

Browser tests normally use a disposable database. Only set `TRADELY_REAL_URL` for an isolated live-data instance suitable for test writes. To probe provider availability separately, run `uv run --no-sync pytest scripts/live_providers.py`. Use `git config core.hooksPath .githooks` to enable the local commit guard.

Python versions and direct dependencies live in [pyproject.toml](pyproject.toml). After dependency changes, update `uv.lock` and regenerate the launcher input with `uv export --locked --no-dev --no-emit-project --no-header --output-file requirements.txt`. Regenerate the client indicator schema with `uv run --no-sync python scripts/export_indicator_schema.py`. Commit npm changes together with `frontend/package-lock.json`.

## Backup and recovery

Portable backups cover selected user records. Keep them private. Market caches and browser-local settings have separate lifecycles. Use Browser backup before switching profiles or ports. Replace `PATH` with a verified backup path and preview a restore before applying it.

```sh
uv run --no-sync python -m app.backup.cli status
uv run --no-sync python -m app.backup.cli create --targets local
uv run --no-sync python -m app.backup.cli verify PATH
uv run --no-sync python -m app.backup.cli restore PATH --dry-run
```

## Code and maintenance

- [Backend](backend/app) and [backend tests](backend/tests) cover API routes, providers, storage, research and calculations.
- [Frontend](frontend/src) and [browser tests](frontend/tests/browser) cover the workstation, charts and user journeys.
- [Scripts](scripts) include startup, verification, export and benchmarking tools.
- See [technical rating sources](backend/docs/TECHNICAL_RATING_SOURCE_AUDIT.md) and [layout guidance](docs/ui/README.md).
