# Database migration report

Schema 14 creates market series, completed candles, retrieval coverage and corporate-action tables. The migration broadens snapshot uniqueness to include provider and adjustment. Active instrument and watchlist metadata routes to Binance or Yahoo Finance.

A SQLite backup was created before development and passed integrity verification. Its SHA-256 is `0f0223c2b5b01d2cad5fc661e16781817933198711b1f5a26ce2d220d6a5e8c3`. A disposable copy of that database migrated from schema 13 to 14. Before and after checks matched one transaction, three indicator preferences, one portfolio revision, 12 quote snapshots and 367,178 archived market bars. Six watchlist identities and display names matched. SQLite quick check was OK and foreign key validation returned zero violations. A second initialization was idempotent.

The application makes a consistent SQLite backup before an additive schema migration. For rollback, stop all Tradely processes, verify the backup, and restore a working copy with the corresponding application revision. Keep the v14 database separately if it has collected observations since the backup.

Portable backups retain the financial and preference data. For optional accumulated candle preservation, take a full SQLite backup while the backend is stopped or use SQLite's backup API from a separate local process. Store that copy outside Git. Market data that has aged out of provider rolling windows may be impossible to regenerate.
