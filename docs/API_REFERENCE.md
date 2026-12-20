# API reference

FastAPI exposes the canonical, complete request/response schema at `/openapi.json` and interactive documentation at `/docs`. Both are available from the local backend at `http://127.0.0.1:8001`. The API is intended for the local application and is protected by the backend's host, origin, peer, rate and request-size checks; do not expose it to an untrusted network.

Application endpoints are grouped under `/api`. Main route families include health and provider status; instrument resolution and analysis; market candles, quotes, synchronization, session windows and price comparisons; prepared analytics; watchlists and sparklines; technical ratings; news; backtests; portfolio transactions, previews and positions; and backup status, creation, verification and restore.

The API schema served by the running application is authoritative. Route names and detailed models can evolve with the source; avoid maintaining a second manually copied OpenAPI listing here. Browser clients normally use same-origin `/api` requests. In Vite development, `VITE_DEV_BACKEND` controls the backend proxy target; `VITE_API_BASE_URL` is an optional typed-client override.

## Research operations

`POST /api/backtests/trend-breakout` defaults to zero fees and slippage and normalized fractional quantities. The legacy cost field supplies commission when an explicit commission is absent. The client can request `execution_mode=venue` with `venue_rules` matching the canonical instrument ID. Missing rules or mismatched identities return 422. Incompatible price bases return 409. Rejected setups are listed in `rejected_entries`. See [methodology](BACKTESTING_METHODOLOGY.md).

Successful responses include an experiment ID, policy and availability metadata, effective range, execution assumptions and trade diagnostics. `GET /api/backtests/experiments/{identity}` retrieves the original result. A missing digest returns 404. Invalid or damaged records return 422.

## Research verification

Strict mode is the default. An incomplete range can return HTTP 409 with detail.code set to incomplete_history and detail.validation containing the calendar, cutoff, issues, missing_count, missing_ranges (half-open UTC windows), partial_count and warm-up counts. Other input refusals can return a text detail. Explicit exploratory_unverified results include validation and a warning. The trade fields exit_time and holding_hours can be null. Use exit_precision, exit_observation, exit_earliest and exit_latest. Initial equity uses the first execution open and subsequent marks use close times.

POST /api/backtests/experiments/{identity}/reproduce uses local inputs and returns experiment_id, dataset_id, matches and differences. Missing objects return 404. Incompatible or legacy records return 409. GET remains available for legacy results. An experiment_id identifies the stored manifest including run metadata. result_id excludes response timing, validation and cache status. dataset_id addresses the preserved simulation frame and provenance.
