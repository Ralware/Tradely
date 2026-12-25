# Local data protection

Keep Tradely on loopback. The production application document allows same-origin scripts and connections. The chart and React layout need inline styles. Swagger and ReDoc retain their own documentation assets. The policy does not apply to Vite development. The local database, backups and experiment archives contain private information and are unencrypted.

Loopback, Host and origin checks protect the HTTP boundary from other machines and cross-origin browser pages. Local processes under the same account can make loopback requests or read files that account owns. Keep the data directory and backups in an account-restricted location. The server applies a 256 KiB request limit and a ten-second body read timeout. History checks and research control requests have their own rate budgets, separate from portfolio and backup writes.

New portable backup files use exclusive creation with owner-only permissions on POSIX. Windows permissions follow inherited directory ACLs. Migration copies are checked with SQLite integrity_check before publication. Restore accepts only configured backup roots. See [backup and recovery](../BACKUP_AND_RECOVERY.md) and [security](../SECURITY.md).

## Historical exposure

The original Git history contains `.env` and `data/tradely.sqlite3` from e79cfc5, its journal files from e6e15ba, and six compressed backups under `backups/portable/` from 9d3a348, 6c4ced3, 36722de and d180259. A saved page and script under `Trading View Source Files/` at 74b77dd triggered possible credential matches. Path and signature checks alone do not establish whether data was real or credentials were active.

Restrict access to existing clones and upstream history. Review those revisions privately, revoke any exposed credentials or sessions, and assess the scope of financial information shared. Coordinate any history rewrite with the repository owner and collaborators. Ignoring a file only affects future tracking. No historical objects were changed.
