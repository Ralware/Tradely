# Security and data integrity

FastAPI retains loopback access controls, origin checks, bounded request bodies and safe request validation. Active provider adapters use fixed public endpoints and exact instrument identities. They require no exchange account credentials and have no order execution paths.

The ledger retains atomic idempotency, preview signing, lot calculations, fees and revision checks. Live reference transactions require verified timestamped quotes. Yahoo Finance delayed prices can inform display valuation. A manual-price record requires a signed preview of the exact entered price and does not substitute a provider mark. Historical provider values in ledger records are preserved.

The secret guard, tracked backup guard and dependency audits were run locally. The OHLCV repository follows an additive migration and full backup. Diagnostics contain provider and watchlist series data, and omit ledger transaction values and private credentials.
