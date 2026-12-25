# API reference

FastAPI exposes the canonical, complete request/response schema at `/openapi.json` and interactive documentation at `/docs`. Both are available from the local backend at `http://127.0.0.1:8001`. The API is intended for the local application and is protected by the backend's host, origin, peer, rate and request-size checks; do not expose it to an untrusted network.

Application endpoints are grouped under `/api`. Main route families include health and provider status; instrument resolution and analysis; market candles, quotes, synchronization, session windows and price comparisons; prepared analytics; watchlists and sparklines; technical ratings; news; backtests; portfolio transactions, previews and positions; and backup status, creation, verification and restore.

The API schema served by the running application is authoritative. Route names and detailed models can evolve with the source; avoid maintaining a second manually copied OpenAPI listing here. Browser clients normally use same-origin `/api` requests. In Vite development, `VITE_DEV_BACKEND` controls the backend proxy target; `VITE_API_BASE_URL` is an optional typed-client override.

## Research operations

`GET /api/backtests/strategies` returns strategy metadata, parameter schemas and candidate defaults. `POST /api/backtests/preflight` accepts a backtest request and reads local metadata for the selected period, calendar, price basis and retention. It returns estimates, blockers, the versioned `request_fingerprint`, and the observed `local_series_revision` before a provider download. The request fingerprint identifies canonical inputs. Completed results separately identify the immutable `dataset_id` and use `comparison_hash` to identify comparable research conditions.

`POST /api/backtests/jobs` queues the configuration and returns a job ID. The worker checks historical availability before loading candles. A rejected history check appears in the job's failed status with its diagnostic. Poll `GET /api/backtests/jobs/{id}` for status or request cancellation with `DELETE /api/backtests/jobs/{id}`. Supply a 32-character lowercase hexadecimal `X-Tradely-Request-Id` to recover a lost response. Distinct IDs for the same active request attach to one job and share its cancellation state. The scheduler admits up to four running or waiting jobs with one worker. A full queue returns HTTP 429 with a structured error and `Retry-After`. The completed status contains a compact result. On restart, interrupted jobs retain recovery instructions and completed experiments and study checkpoints remain on disk.

`POST /api/backtests/trend-breakout` returns the full result and uses the same scheduler as jobs and saved experiment reproduction. It defaults to zero fees and slippage and normalized fractional quantities. The legacy cost field supplies commission when an explicit commission is absent. The client can request `execution_mode=venue` with `venue_rules` matching the canonical instrument ID. Missing rules or mismatched identities return 422. Incompatible price bases return 409. Rejected setups are listed in `rejected_entries`. See [methodology](BACKTESTING_METHODOLOGY.md).

Successful responses include an experiment ID, policy and availability metadata, effective range, execution assumptions and trade diagnostics. `GET /api/backtests/experiments/{identity}` retrieves the original result. A missing digest returns 404. Invalid or damaged records return 422.

Use `GET /api/backtests/experiments` for 30 records per page. Query parameters include `offset`, `query`, `interval`, `strategy`, `variant` and the UTC evaluation dates `start` and `end`. Add `compact=true` to a detail request for sampled chart data. The `/trades` suffix supports pages, direction, outcome, exit reason, text search, entry dates and sorting. The `/trades.csv` suffix exports the full trade ledger. The `/prices` suffix returns a bounded window of exact archived candles around an optional UTC `anchor`.

Use `POST /api/backtests/experiments/{identity}/metadata` to update an experiment's display name and notes. The `/export` suffix produces a portable input, result and annotation bundle. `DELETE /api/backtests/experiments/{identity}` moves the manifest to the archive's `removed` directory.

`POST /api/backtests/studies` queues a study from strict saved experiment IDs. The request fixes candidate search, training cutoff, validation window, untouched holdout start, ranking criterion and trial budget. Repeating the original plan and inputs resumes its checkpoints.

## Research verification

Strict mode is the default. An incomplete range can return HTTP 409 with detail.code set to incomplete_history and detail.validation containing the calendar, cutoff, issues, missing_count, missing_ranges (half-open UTC windows), partial_count and warm-up counts. Other input refusals can return a text detail. Explicit exploratory_unverified results include validation and a warning. The trade fields exit_time and holding_hours can be null. Use exit_precision, exit_observation, exit_earliest and exit_latest. Initial equity uses the first execution open and subsequent marks use close times.

POST /api/backtests/experiments/{identity}/reproduce uses local inputs and returns experiment_id, dataset_id, matches and differences. Missing objects return 404. Incompatible or legacy records return 409. GET remains available for legacy results. An experiment_id identifies the stored manifest including run metadata. result_id excludes response timing, validation and cache status. dataset_id addresses the preserved simulation frame and provenance.
