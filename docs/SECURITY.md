# Security

Tradely is designed for a single owner on loopback. Keep application credentials in ignored local configuration and keep financial data, SQLite files, and backups outside Git. The bridge rejects non-loopback binds, validates host and origin, and serves read-only provider operations. Repository guards reject suspicious tracked credential patterns and prohibited storage artifacts.

The history audit confirmed that six portable backup versions and SQLite files are reachable from the public `main` history. Five backups contain transaction and watchlist rows. The audit also found a historical `.env` path and potential credential-pattern matches limited to four vendored TradingView paths. A pattern match alone does not establish exposure of a live credential. See the [audit report](FINAL_AUDIT_REPORT.md) for scan limits and repository-owner remediation.

Portfolio recovery keeps only the opaque submission key in browser storage. Signed preview checks continue to protect financial recording. Status returns a transaction ID when the request is committed. Cancelling an uncommitted request records a durable block against later commits with the same key.
