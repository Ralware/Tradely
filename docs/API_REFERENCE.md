# API reference

FastAPI exposes the canonical, complete request/response schema at `/openapi.json` and interactive documentation at `/docs`. Both are available from the local backend at `http://127.0.0.1:8001`. The API is intended for the local application and is protected by the backend's host, origin, peer, rate and request-size checks; do not expose it to an untrusted network.

Application endpoints are grouped under `/api`. Main route families include health and provider status; instrument resolution and analysis; market candles, quotes, synchronization, session windows and price comparisons; prepared analytics; watchlists and sparklines; technical ratings; news; backtests; portfolio transactions, previews and positions; and backup status, creation, verification and restore.

The API schema served by the running application is authoritative. Route names and detailed models can evolve with the source; avoid maintaining a second manually copied OpenAPI listing here. Browser clients normally use same-origin `/api` requests. In Vite development, `VITE_DEV_BACKEND` controls the backend proxy target; `VITE_API_BASE_URL` is an optional typed-client override.

## Research operations

`POST /api/backtests/trend-breakout` defaults to zero fees and slippage and normalized fractional quantities. The legacy cost field supplies commission when an explicit commission is absent. The client can request `execution_mode=venue` with `venue_rules` matching the canonical instrument ID. Missing rules or mismatched identities return 422. Incompatible price bases return 409. Rejected setups are listed in `rejected_entries`. See [methodology](BACKTESTING_METHODOLOGY.md).

Successful responses include an experiment ID, policy and availability metadata, effective range, execution assumptions and trade diagnostics. `GET /api/backtests/experiments/{identity}` retrieves the original result. A missing digest returns 404. Invalid or damaged records return 422.
