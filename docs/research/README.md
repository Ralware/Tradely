# Reproducible research

Start in Backtesting. Daily bars are the initial selection. The 1D, 4H and 1H timeframes each have three independent, browser-persisted variant drafts. Use **Latest completed candle** to advance the evaluation end with the available data or **Fixed historical date** to retain a specific UTC date. Save a named indicator preset to reuse it on that timeframe. An experiment records the immutable request, execution assumptions, actual evaluation window and result.

## Reopening runs

Recent experiments shows up to 30 records from a persistent local index. Opening a record adds it to the comparison without requesting market history. The archive lives next to the database with an added `.experiments` suffix. Each compressed JSON filename identifies its uncompressed content by a SHA-256 digest. The loader verifies that digest. Comparison identity uses the effective dates, evaluation data and observation clocks, instrument, adjustment basis, execution assumptions, direction and engine revision. Fixed evaluation dates keep the comparison meaningful when configs require different warm-up lengths.

The datasets subdirectory holds the exact simulation observations and recorded timing boundaries. The reproduction API compares fields using the original inputs and requires the recorded engine source digest and dependency versions. Changes to session rules affect that digest. Use the original checkout and lockfile to reproduce a run from an earlier engine. Older result manifests can still be opened. Comparison eligibility for older manifests without a comparison hash is unverified. The SQLite read index is rebuilt from the archives as needed. A removed manifest can be restored by moving its digest-named file from `removed` back to the archive root. See the [reproduction API](../API_REFERENCE.md) and the [research backup procedure](../BACKUP_AND_RECOVERY.md#research-bundles).

## Offline validation

`app.research.registry` defines the strategy interface. A strategy supplies a parameter model, supported intervals and execution modes, indicators, warm-up rules, search axes, and directional decisions on the signal index. Backtest and study requests use the registered model, and the browser renders scalar fields from the model schema and registry metadata. The simulator owns order chronology, quantity limits, fees, marking and statistics.

`app.research.validation.walk_forward` accepts a mapping of canonical IDs to chronological pandas frames with explicit UTC `expected_close_at` columns, a Plan and a threading Event. Supply one compatible market, currency basis and interval per batch. Predeclare the search, first training cutoff, final holdout boundary, validation window length, total simulation budget, family error rate and seed. Use point-in-time universes and verified price bases. Survivorship bias remains a property of the input universe.

Training can expand through each cutoff or use a fixed rolling window. Selection uses the declared training metric and minimum trade count. Ties resolve by candidate order. Candidates share an evaluation start after the longest required warm-up. Validation and final holdout runs start flat with preceding observations for warm-up. The final window runs once per selected configuration and instrument. A published minimum-trade rule can leave a fold without a qualifying candidate. The reported Bonferroni alpha is a comparison threshold. The trial ledger records successful and failed attempts and resumes the same plan using compatible data and simulation dependencies.

The workspace supports explicit candidate overrides, full grids up to 64 candidates and seeded samples of larger grids. The complete study budget includes every prospective training, validation and holdout attempt, with up to 256 attempts and eight saved input datasets. Inputs use verified history and inherit each experiment's normalized execution assumptions. Mixed instruments retain their own calendars, timeframes and currencies. Performance is reported independently for each instrument.

The optional bootstrap draws as many net trade P&Ls as observed, independently with replacement, and returns the 5th, 50th and 95th percentiles of the sum over 1,000 draws. It assumes exchangeable trades and fixed sizing. Serial dependence, compounding and future liquidity are outside this model. No parameters are certified as optimized.

See [signal, execution and performance conventions](../BACKTESTING_METHODOLOGY.md).

## Independent candidate configurations

The Python registry exposes `research_variants()` with three separate channel-length hypotheses for each of 1D, 4H and 1H. The Phase II report contains the BTCUSDT and ETHUSDT results, including cost sensitivity and sample counts. The registered presets remain unqualified for production. [Phase II research results](../verification/BACKTESTING_PHASE_II.md#research-results)

## Registered datasets and batch execution

Use the [dataset registration API](../API_REFERENCE.md) to save an immutable strict dataset without running a strategy over it. Submit a study with its ID and a training cutoff, validation step and final holdout boundary. The application completes training and validation, then seals the plan. Revealing the final holdout uses the exact plan and candidate selection. Existing experiment inputs may already have been inspected. The application records overlapping reveals per listing within the workspace. It cannot verify who has seen the market history elsewhere.

The offline worker accepts one study request per line in a JSONL manifest. Run from the repository with the project installed, or put `backend` on `PYTHONPATH`.

```text
python scripts/run_research_batch.py data/tradely.sqlite3 plans.jsonl batch.sqlite3 --budget 512 --workers 2
```

Each study uses the interactive request schema and retains its own statistical family. The batch enforces a shared reserved attempt ceiling, deduplicates requests for the current engine, processes bounded chunks in up to four processes, and stores results in the SQLite ledger. Rerun the same manifest and ledger to resume. The command reports newly executed and failed trials for that invocation, reused study checkpoints, and trials recovered from completed batch ledger entries. Use a fresh prospective period when qualifying a candidate after earlier holdout review.

The deterministic throughput check uses 720 synthetic 1H bars in a temporary workspace. It measures sealing and revealing a holdout separately and checks batch resume without counting reused trials as new research.

```text
uv run --no-sync python scripts/benchmark_research_batch.py --trials 100 --workers 2
```
