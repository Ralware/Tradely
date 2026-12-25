# Backup and recovery

Portable backups use compressed, versioned JSON with checksums and selected user tables. They exclude market-data and analytics caches. Use the existing create, verify, dry-run, and confirmed restore workflow described in the [README](../README.md). Store backups on private storage.

Schema 12 also backfills position direction and action for legacy rows. The restore path maps older transaction intents before validating each direction's balance. Schema 11 adds a table of cancelled transaction identities. The database initializer takes a pre-migration copy before upgrading an existing database. The table contains only idempotency keys and is local operational state, so portable exports still contain the ledger and existing essential user tables. A portable restore into a fresh database will therefore recover confirmed transactions but can require rechecking an unresolved browser request.

If only the confirmation response was lost, use the Portfolio recovery controls. Restoring a backup is a separate operation.

## Research bundles

The ledger archive remains independent. Use a private directory outside Git. From the repository root in PowerShell with the locked environment installed, set the database argument to the actual SQLite path. The restore destination is a base name for sibling directories and does not open or write the ledger.

```powershell
$env:PYTHONPATH = "backend"
uv run --no-sync python -m app.research.recovery export data/tradely.sqlite3 private.research-bundle
uv run --no-sync python -m app.research.recovery preview data/recovered.sqlite3 private.research-bundle
uv run --no-sync python -m app.research.recovery restore data/recovered.sqlite3 private.research-bundle
```

Add `--studies PATH` to include study checkpoints, inputs, preregistration records and the holdout reveal ledger. The bundle always includes archived experiments and registered datasets. Keep source frames for older studies that lack input references. Use `study_inputs(directory, identity)` in `app.research.studies` to check the recovered universe. SQLite read indexes regenerate from the restored archives. Browser settings use the separate procedure below.

Use a fresh destination, stop active writers and preview first. The unencrypted gzip bundle carries a version and SHA-256 checksum. Only accept trusted files. Checksums detect corruption and do not authenticate a sender. The expanded JSON limit is 128 MiB. Publication requires a local filesystem supporting hard links. Restore checks all references first, writes datasets before manifests, reuses verified duplicates and refuses study collisions. Publication is per object. An interruption can leave a partial new directory. Retry to a fresh destination and verify a reproduced experiment before retiring original copies. There is no automatic research deletion.

## Browser settings

Open /preferences.html on the same local origin and port as your workspace. Download the private browser backup. It covers chart drawings, studies, alerts, viewport and indicator preferences, saved presets, recent experiment references and workspace preferences. Pending transaction keys, cached quotes, session state and IndexedDB are excluded. Use the separate ledger and research procedures above for durable financial records.

For recovery, close other Tradely tabs, open the same page in the destination profile and choose a trusted backup. Review the missing count before restoring. The browser checks the SHA-256 checksum, allowed keys and a 32 MiB file limit. Existing keys are never overwritten. Reopen Tradely afterward. A checksum is not proof of origin. Browser storage quotas and profile policies still apply.
