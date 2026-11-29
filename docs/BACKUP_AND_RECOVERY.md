# Backup and recovery

Portable backups use compressed, versioned JSON with checksums and selected user tables. They exclude market-data and analytics caches. Use the existing create, verify, dry-run, and confirmed restore workflow described in the [README](../README.md). Store backups on private storage.

Schema 12 also backfills position direction and action for legacy rows. The restore path maps older transaction intents before validating each direction's balance. Schema 11 adds a table of cancelled transaction identities. The database initializer takes a pre-migration copy before upgrading an existing database. The table contains only idempotency keys and is local operational state, so portable exports still contain the ledger and existing essential user tables. A portable restore into a fresh database will therefore recover confirmed transactions but can require rechecking an unresolved browser request.

If only the confirmation response was lost, use the Portfolio recovery controls. Restoring a backup is a separate operation.
