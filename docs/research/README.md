# Reproducible research

Start in Backtesting. Daily bars are the initial selection. Hourly, two-hour, four-hour and weekly drafts are independent during the session. Save a named preset to reuse it on that timeframe. Existing presets without an interval remain available for explicit loading as Legacy. A preset records an indicator configuration. An experiment also records execution assumptions and the result.

## Reopening runs

Recent experiments shows the last 30 successful runs indexed by this browser. Opening a record adds it to the comparison without requesting market history. The full archive is in a sibling directory named after the database with an added `.experiments` suffix. Each gzip JSON filename is the SHA-256 digest of its uncompressed payload. The loader verifies the digest. Timestamps and cache hits may differ across runs. Compare the OHLCV fingerprint, availability digest, basis revision, strategy revision, source digest, evaluation window, costs and risk before comparing returns.

The records contain local research information. Copy this directory separately when moving computers. Portable ledger backups do not include it. Clearing the browser removes the recent index. An individual saved record can still be retrieved with its digest through the [local API](../API_REFERENCE.md). There is no automatic archive pruning. New records preserve the exact simulation rows and closing boundaries in the datasets subdirectory. Select **Reproduce from saved data** to recompute all simulator fields using the original configuration. A different backend digest or dependency version blocks reproduction. Pre-2.1 archives retain results only. Use the [research backup procedure](../BACKUP_AND_RECOVERY.md#research-bundles) when moving archives.

## Offline validation

`app.research.registry` defines the strategy interface. The Trend + Donchian implementation returns directional entry and exit arrays and stop distances on the signal index. The simulator owns order chronology, quantity limits, fees, marking and statistics. Registering another strategy also requires its own request adapter and controls.

`app.research.validation.walk_forward` accepts a mapping of canonical IDs to chronological pandas frames with explicit UTC `expected_close_at` columns, a Plan and a threading Event. Supply one compatible market, currency basis and interval per batch. Predeclare every parameter combination, the first training cutoff, the final holdout boundary, validation window length in days, total training trial budget, family error rate and seed. Use point-in-time universes and verified price bases. The runner cannot reconstruct delisted instruments or correct a biased input universe.

Training expands through each cutoff. Candidates are ranked only by training net return, with ties resolved by input order. Each evaluation starts flat with prior history for indicator warm-up. The last evaluation uses the untouched final window once per instrument. The iterator yields failed and successful trials. Persist every yielded record when running a study. Cancellation is checked between simulations. The runner executes one simulation at a time. The reported Bonferroni alpha is a threshold, not a p-value or a significance claim.

The optional bootstrap draws as many net trade P&Ls as observed, independently with replacement, and returns the 5th, 50th and 95th percentiles of the sum over 1,000 draws. It assumes exchangeable trades and fixed sizing. Serial dependence, compounding and future liquidity are outside this model. No parameters are certified as optimized.

See [signal, execution and performance conventions](../BACKTESTING_METHODOLOGY.md).

## Independent candidate configurations

The Python registry exposes research_variants() with three untested channel-length hypotheses for each of 1D, 4H and 1H. Each has its own configuration instance. Budget the complete family and all training folds in the study plan. The existing study runner pre-registers exact variants and checkpoints trials. Only reuse of the same plan and inputs resumes an existing study. A new study can reuse a holdout, so record prior use and reserve a fresh holdout after tuning. These are experimental choices without statistical qualification.
