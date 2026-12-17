# Service boundaries

See the [system diagram](../ARCHITECTURE.md) and [API contracts](../API_REFERENCE.md). FastAPI composes routers for instruments, watchlists, portfolio, quote streaming and backtests under the existing API prefix. Shared instrument resolution and candle serialization live in `api/shared.py`. The central router in `api/routes.py` also registers health, market data, precomputed analytics, instrument analysis and instrument news. Each group owns its own handlers.

SQLite schema version 16 is unchanged. Database owns initialization, migrations, connection configuration and atomic ledger writes. The news, quote and instrument repositories share its connection factory. Catalogue updates and watchlist writes live in `repositories/instruments.py`. Migrations pass their open connection to the instrument upsert so the write stays in the migration transaction. Candle storage remains in `core/candle_repository.py`. The [research archive](../research/README.md) is separate from SQLite.

REST, SSE, backtests and on-demand analytics have separate admission limits of 32, 8, 2 and 4 requests per process. Saturation returns HTTP 429 with a retry delay. The stream has a bounded 300-item queue and cancels its producer on close. Cancellation cannot forcibly stop a synchronous provider call already executing in a thread.
