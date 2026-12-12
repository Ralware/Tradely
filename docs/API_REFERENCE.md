# API reference

FastAPI exposes the canonical, complete request/response schema at `/openapi.json` and interactive documentation at `/docs`. Both are available from the local backend at `http://127.0.0.1:8001`. The API is intended for the local application and is protected by the backend's host, origin, peer, rate and request-size checks; do not expose it to an untrusted network.

Application endpoints are grouped under `/api`. Main route families include health and provider status; instrument resolution and analysis; market candles, quotes, synchronization, session windows and price comparisons; prepared analytics; watchlists and sparklines; technical ratings; news; backtests; portfolio transactions, previews and positions; and backup status, creation, verification and restore.

The API schema served by the running application is authoritative. Route names and detailed models can evolve with the source; avoid maintaining a second manually copied OpenAPI listing here. Browser clients normally use same-origin `/api` requests. In Vite development, `VITE_DEV_BACKEND` controls the backend proxy target; `VITE_API_BASE_URL` is an optional typed-client override.
