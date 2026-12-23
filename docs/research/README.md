# Reproducible research

Start in Backtesting. Daily bars are the initial selection. The 1D, 4H and 1H timeframes each have three independent, browser-persisted variant drafts. Save a named indicator preset to reuse it on that timeframe. Existing presets without an interval remain available for explicit loading. An experiment records the immutable request, execution assumptions, actual evaluation window and result.

## Reopening runs

Recent experiments shows up to 30 records from a persistent local index. Opening a record adds it to the comparison without requesting market history. The archive lives next to the database with an added `.experiments` suffix. Each compressed JSON filename identifies its uncompressed content by a SHA-256 digest. The loader verifies that digest. Comparison identity uses the effective dates, evaluation data and observation clocks, instrument, adjustment basis, execution assumptions, direction and engine revision. Fixed evaluation dates keep the comparison meaningful when configs require different warm-up lengths.

The datasets subdirectory holds the exact simulation observations and recorded timing boundaries. Select **Reproduce from saved data** to compare fields using the original inputs. The check requires compatible simulation source and dependency versions. Older result manifests can still be opened. Copy the research archive separately when moving computers or export an individual bundle. The archive has no automatic pruning. A removed manifest can be restored by moving its digest-named file from `removed` back to the archive root. Use the [research backup procedure](../BACKUP_AND_RECOVERY.md#research-bundles) for portable bundles.

## Offline validation

`app.research.registry` defines the strategy interface. The Trend + Donchian implementation returns directional entry and exit arrays and stop distances on the signal index. The simulator owns order chronology, quantity limits, fees, marking and statistics. Registering another strategy also requires its own request adapter and controls.

`app.research.validation.walk_forward` accepts a mapping of canonical IDs to chronological pandas frames with explicit UTC `expected_close_at` columns, a Plan and a threading Event. Supply one compatible market, currency basis and interval per batch. Predeclare every parameter combination, the first training cutoff, the final holdout boundary, validation window length in days, total training trial budget, family error rate and seed. Use point-in-time universes and verified price bases. The runner cannot reconstruct delisted instruments or correct a biased input universe.

Training can expand through each cutoff or use a fixed rolling window. Selection uses the declared training metric and minimum trade count. Ties resolve by candidate order. Candidates share an evaluation start after the longest required warm-up. Validation and final holdout runs start flat with preceding observations for warm-up. The final window runs once per selected configuration and instrument. A published minimum-trade rule can leave a fold without a qualifying candidate. The reported Bonferroni alpha is a comparison threshold. The trial ledger records successful and failed attempts and resumes the same plan using compatible data and simulation dependencies.

The workspace supports explicit candidate overrides, full grids up to 64 candidates and seeded samples of larger grids. The complete study budget includes every prospective training, validation and holdout attempt, with up to 256 attempts and eight saved input datasets. Inputs use verified history and inherit each experiment's normalized execution assumptions. Mixed instruments retain their own calendars, timeframes and currencies. Performance is reported independently for each instrument.

The optional bootstrap draws as many net trade P&Ls as observed, independently with replacement, and returns the 5th, 50th and 95th percentiles of the sum over 1,000 draws. It assumes exchangeable trades and fixed sizing. Serial dependence, compounding and future liquidity are outside this model. No parameters are certified as optimized.

See [signal, execution and performance conventions](../BACKTESTING_METHODOLOGY.md).

## Independent candidate configurations

The Python registry exposes research_variants() with three untested channel-length hypotheses for each of 1D, 4H and 1H. Each has its own configuration instance. Budget the complete family and all training folds in the study plan. The existing study runner pre-registers exact variants and checkpoints trials. Only reuse of the same plan and inputs resumes an existing study. A new study can reuse a holdout, so record prior use and reserve a fresh holdout after tuning. These are experimental choices without statistical qualification.
