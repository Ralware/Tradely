# Storage and caching

SQLite is the durable local store for user records, market candles, coverage metadata, dataset revisions, queued analytics work and prepared snapshots. Browser memory and IndexedDB cache selected data for responsiveness; they are accelerators, not the source of truth. Snapshot reuse must validate identity and revision metadata rather than assuming cached results are current.

Market history and user records are preserved through migrations and backup/restore workflows. Do not reset the database or delete user data as a cleanup measure. Backups can contain sensitive financial information and are checksummed rather than encrypted; keep them outside version control and protect them at rest.

See [Backup and Recovery](../BACKUP_AND_RECOVERY.md), [Timeframe Cache Architecture](../TIMEFRAME_CACHE_ARCHITECTURE.md), and [Watchlist Synchronization](../WATCHLIST_SYNCHRONIZATION.md).